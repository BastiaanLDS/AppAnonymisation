import hashlib
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.domain.enums import ArtifactKind, EntitySource, EntityStatus, JobStatus, JobType
from app.models.document import Document
from app.models.document_artifact import DocumentArtifact
from app.models.entity import Entity
from app.models.processing_job import ProcessingJob
from app.models.project_member import ProjectMember
from app.schemas.detection import EntityDetectionResponse
from app.services.entity_detection import detect_entities
from app.services.object_storage import download_artifact

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["detection"])


@router.get("/{document_id}/detections", response_model=EntityDetectionResponse)
def get_project_document_detections(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> EntityDetectionResponse:
    """Return detections for one document without modifying them."""
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    entities = list(
        db.scalars(
            select(Entity)
            .where(Entity.document_id == document.id)
            .order_by(Entity.char_start, Entity.char_end, Entity.id)
        ).all()
    )
    return EntityDetectionResponse(
        document_id=document.id,
        status="detected" if entities else "empty",
        detected_count=len(entities),
        entities=[
            {
                "id": entity.id,
                "entity_type": entity.entity_type,
                "text": entity.surface_text,
                "char_start": entity.char_start,
                "char_end": entity.char_end,
                "confidence": entity.confidence,
                "status": entity.status.value,
                "recognizer": entity.recognizer,
            }
            for entity in entities
        ],
    )


@router.post("/{document_id}/detect", response_model=EntityDetectionResponse)
def detect_project_document_entities(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> EntityDetectionResponse:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    text_artifact = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document.id,
            DocumentArtifact.kind == ArtifactKind.TEXT,
        )
    )
    if text_artifact is None:
        raise HTTPException(status_code=409, detail="Extract document text before detection")

    existing = db.scalar(select(Entity.id).where(Entity.document_id == document.id).limit(1))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Entities have already been detected for this document")

    try:
        text_bytes = download_artifact(text_artifact.storage_key)
        extracted_text = text_bytes.decode("utf-8")
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to read extracted text from storage") from None

    profile = document.profile
    threshold = profile.confidence_threshold if profile else 0.7
    detections = detect_entities(extracted_text, threshold)

    input_hash = hashlib.sha256(
        f"{text_artifact.checksum_sha256}:hybrid-fr-detector-v7".encode("utf-8")
    ).hexdigest()
    now = datetime.now(timezone.utc)
    job = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.document_id == document.id,
            ProcessingJob.type == JobType.DETECT,
            ProcessingJob.input_hash == input_hash,
        )
    )
    if job is None:
        job = ProcessingJob(
            document_id=document.id,
            type=JobType.DETECT,
            status=JobStatus.SUCCEEDED,
            attempt=1,
            progress=100,
            stage="entities_detected",
            input_hash=input_hash,
            profile_id=document.profile_id,
            profile_version=document.profile_version,
            created_by=membership.user_id,
            started_at=now,
            finished_at=now,
        )
        db.add(job)
    else:
        # The same document content and detector version can be processed again
        # after its previous entities have been removed. Reuse the unique job
        # record and increment its attempt instead of violating the unique key.
        job.status = JobStatus.SUCCEEDED
        job.attempt += 1
        job.progress = 100
        job.stage = "entities_detected"
        job.profile_id = document.profile_id
        job.profile_version = document.profile_version
        job.created_by = membership.user_id
        job.error_code = None
        job.error_detail = None
        job.started_at = now
        job.finished_at = now
    db.flush()

    entities = [
        Entity(
            document_id=document.id,
            job_id=job.id,
            entity_type=item.entity_type,
            page_number=1,
            char_start=item.start,
            char_end=item.end,
            surface_text=item.text,
            normalized_value=item.text,
            confidence=item.confidence,
            source=(
                EntitySource.SPACY
                if item.recognizer.startswith("spacy_")
                else EntitySource.REGEX
            ),
            recognizer=item.recognizer,
            status=EntityStatus.SUGGESTED,
            bboxes=[],
        )
        for item in detections
    ]
    db.add_all(entities)
    db.commit()

    return EntityDetectionResponse(
        document_id=document.id,
        status="detected",
        detected_count=len(entities),
        entities=[
            {
                "id": entity.id,
                "entity_type": entity.entity_type,
                "text": entity.surface_text,
                "char_start": entity.char_start,
                "char_end": entity.char_end,
                "confidence": entity.confidence,
                "status": entity.status.value,
                "recognizer": entity.recognizer,
            }
            for entity in entities
        ],
    )


@router.delete("/{document_id}/detections")
def reset_project_document_detections(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str | int]:
    """Remove detections for one document while preserving its source and extraction."""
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

    entities = list(
        db.scalars(
            select(Entity).where(Entity.document_id == document.id)
        ).all()
    )
    deleted_count = len(entities)
    for entity in entities:
        # Entity.reviews uses delete-orphan cascade, so review comments and
        # correction proposals are removed with the detection they concern.
        db.delete(entity)

    db.commit()
    return {
        "document_id": str(document.id),
        "status": "reset",
        "deleted_entities": deleted_count,
    }
