import hashlib
from datetime import datetime, timezone
from pathlib import PurePath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.domain.enums import ArtifactKind, EntityStatus, JobStatus, JobType
from app.models.document import Document
from app.models.document_artifact import DocumentArtifact
from app.models.entity import Entity
from app.models.processing_job import ProcessingJob
from app.models.project_member import ProjectMember
from app.schemas.pseudonymization import (
    AnonymizedTextResponse,
    AnonymizedTextVersion,
    AnonymizedTextVersionsResponse,
    PseudonymizationPreparationResponse,
    PseudonymizedEntity,
)
from app.services.document_anonymization import render_anonymized_text
from app.services.document_csv_anonymization import render_anonymized_csv
from app.services.document_xlsx_anonymization import render_anonymized_xlsx
from app.services.object_storage import download_original
from app.services.object_storage import download_artifact, upload_artifact
from app.services.pseudonymization import prepare_document_pseudonyms

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["anonymization"])


@router.post(
    "/{document_id}/prepare-anonymization",
    response_model=PseudonymizationPreparationResponse,
)
def prepare_document_anonymization(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> PseudonymizationPreparationResponse:
    try:
        assignments = prepare_document_pseudonyms(db, project_id, document_id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        if str(exc) == "Document not found":
            raise HTTPException(status_code=404, detail=str(exc)) from None
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except Exception:
        db.rollback()
        raise

    return PseudonymizationPreparationResponse(
        document_id=document_id,
        prepared_count=len(assignments),
        entities=[
            PseudonymizedEntity(entity_id=entity_id, pseudonym=pseudonym)
            for entity_id, pseudonym in assignments
        ],
        status="prepared",
        note="Pseudonym assignments are prepared; the source document has not yet been rewritten.",
    )


@router.post(
    "/{document_id}/anonymize-text",
    response_model=AnonymizedTextResponse,
)
def anonymize_project_text_document(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> AnonymizedTextResponse:
    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if PurePath(document.original_filename.lower()).suffix != ".txt":
        raise HTTPException(
            status_code=415,
            detail="This first anonymized export supports TXT files only; CSV and XLSX exports are not enabled yet.",
        )

    text_artifact = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.TEXT,
        )
    )
    if text_artifact is None:
        raise HTTPException(status_code=409, detail="Extract document text before anonymization")

    try:
        source_text = download_artifact(text_artifact.storage_key).decode("utf-8")
        assignments = prepare_document_pseudonyms(db, project_id, document_id)
        entities = list(
            db.scalars(
                select(Entity).where(
                    Entity.document_id == document_id,
                    Entity.status.in_([EntityStatus.ACCEPTED, EntityStatus.EDITED]),
                )
            ).all()
        )
        if not entities:
            raise ValueError("No accepted or edited entities are available for anonymization")
        anonymized_text = render_anonymized_text(source_text, entities)
        output_bytes = anonymized_text.encode("utf-8")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception:
        db.rollback()
        raise HTTPException(status_code=502, detail="Unable to prepare anonymized text") from None

    now = datetime.now(timezone.utc)
    previous_versions = db.scalar(
        select(func.count()).select_from(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_TEXT,
        )
    ) or 0
    version = previous_versions + 1
    input_hash = hashlib.sha256(
        f"{text_artifact.checksum_sha256}:pseudonymized-text-v1:version-{version}".encode("utf-8")
    ).hexdigest()
    job = ProcessingJob(
        document_id=document_id,
        type=JobType.APPLY,
        status=JobStatus.SUCCEEDED,
        attempt=1,
        progress=100,
        stage="anonymized_text_created",
        input_hash=input_hash,
        profile_id=document.profile_id,
        profile_version=document.profile_version,
        created_by=membership.user_id,
        started_at=now,
        finished_at=now,
    )
    db.add(job)
    db.flush()
    filename = PurePath(document.original_filename).stem + ".anonymized.txt"
    storage_key = f"projects/{project_id}/documents/{document_id}/artifacts/anonymized-text/v{version}/{job.id}.txt"
    try:
        upload_artifact(storage_key, output_bytes, "text/plain; charset=utf-8")
        db.add(
            DocumentArtifact(
                document_id=document_id,
                kind=ArtifactKind.ANONYMIZED_TEXT,
                storage_key=storage_key,
                checksum_sha256=hashlib.sha256(output_bytes).hexdigest(),
                size_bytes=len(output_bytes),
                job_id=job.id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save anonymized text artifact") from None

    return AnonymizedTextResponse(
        document_id=document_id,
        status="anonymized",
        artifact_kind=ArtifactKind.ANONYMIZED_TEXT.value,
        filename=filename,
        replaced_entity_count=len(assignments),
        byte_count=len(output_bytes),
        version=version,
        created_at=now,
    )



@router.get(
    "/{document_id}/anonymized-text/versions",
    response_model=AnonymizedTextVersionsResponse,
)
def list_anonymized_text_versions(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> AnonymizedTextVersionsResponse:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    artifacts = list(
        db.scalars(
            select(DocumentArtifact)
            .where(
                DocumentArtifact.document_id == document_id,
                DocumentArtifact.kind == ArtifactKind.ANONYMIZED_TEXT,
            )
            .order_by(DocumentArtifact.created_at.asc(), DocumentArtifact.id.asc())
        ).all()
    )
    stem = PurePath(document.original_filename).stem
    return AnonymizedTextVersionsResponse(
        document_id=document_id,
        versions=[
            AnonymizedTextVersion(
                version=index,
                filename=f"{stem}.anonymized.v{index}.txt",
                checksum_sha256=artifact.checksum_sha256,
                byte_count=artifact.size_bytes,
                created_at=artifact.created_at,
            )
            for index, artifact in enumerate(artifacts, start=1)
        ],
        latest_version=len(artifacts) or None,
    )


@router.get("/{document_id}/anonymized-text/versions/{version}")
def download_anonymized_text_version(
    project_id: UUID,
    document_id: UUID,
    version: int,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    if version < 1:
        raise HTTPException(status_code=422, detail="Version must be greater than zero")
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    artifact = db.scalar(
        select(DocumentArtifact)
        .where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_TEXT,
        )
        .order_by(DocumentArtifact.created_at.asc(), DocumentArtifact.id.asc())
        .offset(version - 1)
        .limit(1)
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Anonymized text version not found")
    try:
        content = download_artifact(artifact.storage_key)
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to download anonymized text version") from None

    filename = f"{PurePath(document.original_filename).stem}.anonymized.v{version}.txt"
    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{document_id}/anonymized-text")
def download_anonymized_text_document(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    artifact = db.scalar(
        select(DocumentArtifact)
        .where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_TEXT,
        )
        .order_by(DocumentArtifact.created_at.desc(), DocumentArtifact.id.desc())
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Anonymized text artifact not found")
    try:
        content = download_artifact(artifact.storage_key)
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to download anonymized text") from None
    filename = PurePath(document.original_filename).stem + ".anonymized.txt"
    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{document_id}/anonymize-csv", response_model=AnonymizedTextResponse)
def anonymize_project_csv_document(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> AnonymizedTextResponse:
    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if PurePath(document.original_filename.lower()).suffix != ".csv":
        raise HTTPException(status_code=415, detail="This endpoint supports CSV files only")

    text_artifact = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.TEXT,
        )
    )
    original_artifact = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ORIGINAL,
        )
    )
    if text_artifact is None or original_artifact is None:
        raise HTTPException(status_code=409, detail="Extract the document before anonymization")

    try:
        extracted_text = download_artifact(text_artifact.storage_key).decode("utf-8")
        original_bytes = download_original(original_artifact.storage_key)
        assignments = prepare_document_pseudonyms(db, project_id, document_id)
        entities = list(
            db.scalars(
                select(Entity).where(
                    Entity.document_id == document_id,
                    Entity.status.in_([EntityStatus.ACCEPTED, EntityStatus.EDITED]),
                ).order_by(Entity.char_start, Entity.id)
            ).all()
        )
        if not entities:
            raise ValueError("No accepted or edited entities are available for anonymization")
        output_bytes, replaced_count = render_anonymized_csv(
            original_bytes, extracted_text, entities
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception:
        db.rollback()
        raise HTTPException(status_code=502, detail="Unable to prepare anonymized CSV") from None

    now = datetime.now(timezone.utc)
    previous_versions = db.scalar(
        select(func.count()).select_from(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_CSV,
        )
    ) or 0
    version = previous_versions + 1
    input_hash = hashlib.sha256(
        f"{document.checksum_sha256}:pseudonymized-csv-v1:version-{version}".encode("utf-8")
    ).hexdigest()
    job = ProcessingJob(
        document_id=document_id,
        type=JobType.APPLY,
        status=JobStatus.SUCCEEDED,
        attempt=1,
        progress=100,
        stage="anonymized_csv_created",
        input_hash=input_hash,
        profile_id=document.profile_id,
        profile_version=document.profile_version,
        created_by=membership.user_id,
        started_at=now,
        finished_at=now,
    )
    db.add(job)
    db.flush()
    stem = PurePath(document.original_filename).stem
    filename = f"{stem}.anonymized.v{version}.csv"
    storage_key = (
        f"projects/{project_id}/documents/{document_id}/artifacts/"
        f"anonymized-csv/v{version}/{job.id}.csv"
    )
    try:
        upload_artifact(storage_key, output_bytes, "text/csv")
        db.add(
            DocumentArtifact(
                document_id=document_id,
                kind=ArtifactKind.ANONYMIZED_CSV,
                storage_key=storage_key,
                checksum_sha256=hashlib.sha256(output_bytes).hexdigest(),
                size_bytes=len(output_bytes),
                job_id=job.id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save anonymized CSV artifact") from None

    return AnonymizedTextResponse(
        document_id=document_id,
        status="anonymized",
        artifact_kind=ArtifactKind.ANONYMIZED_CSV.value,
        filename=filename,
        replaced_entity_count=replaced_count,
        byte_count=len(output_bytes),
        version=version,
        created_at=now,
    )


@router.get("/{document_id}/anonymized-csv/versions", response_model=AnonymizedTextVersionsResponse)
def list_anonymized_csv_versions(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> AnonymizedTextVersionsResponse:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    artifacts = list(
        db.scalars(
            select(DocumentArtifact)
            .where(
                DocumentArtifact.document_id == document_id,
                DocumentArtifact.kind == ArtifactKind.ANONYMIZED_CSV,
            )
            .order_by(DocumentArtifact.created_at.asc(), DocumentArtifact.id.asc())
        ).all()
    )
    stem = PurePath(document.original_filename).stem
    return AnonymizedTextVersionsResponse(
        document_id=document_id,
        versions=[
            AnonymizedTextVersion(
                version=index,
                filename=f"{stem}.anonymized.v{index}.csv",
                checksum_sha256=artifact.checksum_sha256,
                byte_count=artifact.size_bytes,
                created_at=artifact.created_at,
            )
            for index, artifact in enumerate(artifacts, start=1)
        ],
        latest_version=len(artifacts) or None,
    )


@router.get("/{document_id}/anonymized-csv/versions/{version}")
def download_anonymized_csv_version(
    project_id: UUID,
    document_id: UUID,
    version: int,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    if version < 1:
        raise HTTPException(status_code=422, detail="Version must be greater than zero")
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    artifact = db.scalar(
        select(DocumentArtifact)
        .where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_CSV,
        )
        .order_by(DocumentArtifact.created_at.asc(), DocumentArtifact.id.asc())
        .offset(version - 1)
        .limit(1)
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Anonymized CSV version not found")
    try:
        content = download_artifact(artifact.storage_key)
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to download anonymized CSV version") from None
    filename = f"{PurePath(document.original_filename).stem}.anonymized.v{version}.csv"
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{document_id}/anonymized-csv")
def download_anonymized_csv_document(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    artifact = db.scalar(
        select(DocumentArtifact)
        .where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_CSV,
        )
        .order_by(DocumentArtifact.created_at.desc(), DocumentArtifact.id.desc())
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Anonymized CSV artifact not found")
    try:
        content = download_artifact(artifact.storage_key)
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to download anonymized CSV") from None
    filename = f"{PurePath(document.original_filename).stem}.anonymized.csv"
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{document_id}/anonymize-xlsx", response_model=AnonymizedTextResponse)
def anonymize_project_xlsx_document(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> AnonymizedTextResponse:
    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if PurePath(document.original_filename.lower()).suffix != ".xlsx":
        raise HTTPException(status_code=415, detail="This endpoint supports XLSX files only")

    text_artifact = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.TEXT,
        )
    )
    original_artifact = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ORIGINAL,
        )
    )
    if text_artifact is None or original_artifact is None:
        raise HTTPException(status_code=409, detail="Extract the document before anonymization")

    try:
        extracted_text = download_artifact(text_artifact.storage_key).decode("utf-8")
        original_bytes = download_original(original_artifact.storage_key)
        assignments = prepare_document_pseudonyms(db, project_id, document_id)
        entities = list(
            db.scalars(
                select(Entity).where(
                    Entity.document_id == document_id,
                    Entity.status.in_([EntityStatus.ACCEPTED, EntityStatus.EDITED]),
                ).order_by(Entity.char_start, Entity.id)
            ).all()
        )
        if not entities:
            raise ValueError("No accepted or edited entities are available for anonymization")
        output_bytes, replaced_count = render_anonymized_xlsx(
            original_bytes, extracted_text, entities
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception:
        db.rollback()
        raise HTTPException(status_code=502, detail="Unable to prepare anonymized XLSX") from None

    now = datetime.now(timezone.utc)
    previous_versions = db.scalar(
        select(func.count()).select_from(DocumentArtifact).where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_XLSX,
        )
    ) or 0
    version = previous_versions + 1
    input_hash = hashlib.sha256(
        f"{document.checksum_sha256}:pseudonymized-xlsx-v1:version-{version}".encode("utf-8")
    ).hexdigest()
    job = ProcessingJob(
        document_id=document_id,
        type=JobType.APPLY,
        status=JobStatus.SUCCEEDED,
        attempt=1,
        progress=100,
        stage="anonymized_xlsx_created",
        input_hash=input_hash,
        profile_id=document.profile_id,
        profile_version=document.profile_version,
        created_by=membership.user_id,
        started_at=now,
        finished_at=now,
    )
    db.add(job)
    db.flush()
    stem = PurePath(document.original_filename).stem
    filename = f"{stem}.anonymized.v{version}.xlsx"
    storage_key = (
        f"projects/{project_id}/documents/{document_id}/artifacts/"
        f"anonymized-xlsx/v{version}/{job.id}.xlsx"
    )
    try:
        upload_artifact(
            storage_key,
            output_bytes,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        db.add(
            DocumentArtifact(
                document_id=document_id,
                kind=ArtifactKind.ANONYMIZED_XLSX,
                storage_key=storage_key,
                checksum_sha256=hashlib.sha256(output_bytes).hexdigest(),
                size_bytes=len(output_bytes),
                job_id=job.id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save anonymized XLSX artifact") from None

    return AnonymizedTextResponse(
        document_id=document_id,
        status="anonymized",
        artifact_kind=ArtifactKind.ANONYMIZED_XLSX.value,
        filename=filename,
        replaced_entity_count=replaced_count,
        byte_count=len(output_bytes),
        version=version,
        created_at=now,
    )


@router.get(
    "/{document_id}/anonymized-xlsx/versions",
    response_model=AnonymizedTextVersionsResponse,
)
def list_anonymized_xlsx_versions(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> AnonymizedTextVersionsResponse:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    artifacts = list(
        db.scalars(
            select(DocumentArtifact)
            .where(
                DocumentArtifact.document_id == document_id,
                DocumentArtifact.kind == ArtifactKind.ANONYMIZED_XLSX,
            )
            .order_by(DocumentArtifact.created_at.asc(), DocumentArtifact.id.asc())
        ).all()
    )
    stem = PurePath(document.original_filename).stem
    return AnonymizedTextVersionsResponse(
        document_id=document_id,
        versions=[
            AnonymizedTextVersion(
                version=index,
                filename=f"{stem}.anonymized.v{index}.xlsx",
                checksum_sha256=artifact.checksum_sha256,
                byte_count=artifact.size_bytes,
                created_at=artifact.created_at,
            )
            for index, artifact in enumerate(artifacts, start=1)
        ],
        latest_version=len(artifacts) or None,
    )


@router.get("/{document_id}/anonymized-xlsx/versions/{version}")
def download_anonymized_xlsx_version(
    project_id: UUID,
    document_id: UUID,
    version: int,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    if version < 1:
        raise HTTPException(status_code=422, detail="Version must be greater than zero")
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    artifact = db.scalar(
        select(DocumentArtifact)
        .where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_XLSX,
        )
        .order_by(DocumentArtifact.created_at.asc(), DocumentArtifact.id.asc())
        .offset(version - 1)
        .limit(1)
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Anonymized XLSX version not found")
    try:
        content = download_artifact(artifact.storage_key)
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to download anonymized XLSX version") from None
    filename = f"{PurePath(document.original_filename).stem}.anonymized.v{version}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{document_id}/anonymized-xlsx")
def download_anonymized_xlsx_document(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    artifact = db.scalar(
        select(DocumentArtifact)
        .where(
            DocumentArtifact.document_id == document_id,
            DocumentArtifact.kind == ArtifactKind.ANONYMIZED_XLSX,
        )
        .order_by(DocumentArtifact.created_at.desc(), DocumentArtifact.id.desc())
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Anonymized XLSX artifact not found")
    try:
        content = download_artifact(artifact.storage_key)
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to download anonymized XLSX") from None
    filename = f"{PurePath(document.original_filename).stem}.anonymized.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
