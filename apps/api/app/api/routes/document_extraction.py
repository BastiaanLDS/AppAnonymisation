import hashlib
import uuid
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.domain.enums import ArtifactKind, DocumentStatus, JobStatus, JobType
from app.models.document import Document
from app.models.document_artifact import DocumentArtifact
from app.models.document_page import DocumentPage
from app.models.processing_job import ProcessingJob
from app.models.project_member import ProjectMember
from app.schemas.extraction import DocumentExtractionResponse
from app.services.document_extraction import extract_document_text
from app.services.object_storage import download_artifact, download_original, upload_artifact

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])


@router.post(
    "/{document_id}/extract",
    response_model=DocumentExtractionResponse,
    status_code=status.HTTP_200_OK,
)
def extract_project_document(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentExtractionResponse:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    existing_text = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document.id,
            DocumentArtifact.kind == ArtifactKind.TEXT,
        )
    )
    if existing_text is not None:
        try:
            existing_bytes = download_artifact(existing_text.storage_key)
            existing_content = existing_bytes.decode("utf-8")
        except Exception:
            raise HTTPException(status_code=502, detail="Unable to read extracted document text") from None
        return DocumentExtractionResponse(
            document_id=document.id,
            status="already_extracted",
            character_count=len(existing_content),
            byte_count=len(existing_bytes),
            artifact_kind=ArtifactKind.TEXT.value,
            extracted_at=existing_text.created_at,
        )

    original = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == document.id,
            DocumentArtifact.kind == ArtifactKind.ORIGINAL,
        )
    )
    if original is None:
        raise HTTPException(status_code=404, detail="Original document artifact not found")

    try:
        original_content = download_original(original.storage_key)
        extracted_text = extract_document_text(document.original_filename, original_content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to read the original document from storage") from None

    text_bytes = extracted_text.encode("utf-8")
    input_hash = hashlib.sha256(
        f"{document.checksum_sha256}:extractor-v1".encode("utf-8")
    ).hexdigest()
    job = ProcessingJob(
        document_id=document.id,
        type=JobType.EXTRACT,
        status=JobStatus.SUCCEEDED,
        attempt=1,
        progress=100,
        stage="text_extracted",
        input_hash=input_hash,
        profile_id=document.profile_id,
        profile_version=document.profile_version,
        created_by=membership.user_id,
        started_at=datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
    )
    db.add(job)
    db.flush()

    storage_key = f"projects/{project_id}/documents/{document.id}/artifacts/text-v1.txt"
    try:
        upload_artifact(storage_key, text_bytes, "text/plain; charset=utf-8")
        artifact = DocumentArtifact(
            document_id=document.id,
            kind=ArtifactKind.TEXT,
            storage_key=storage_key,
            checksum_sha256=hashlib.sha256(text_bytes).hexdigest(),
            size_bytes=len(text_bytes),
            job_id=job.id,
        )
        page = DocumentPage(
            document_id=document.id,
            page_number=1,
            width=0,
            height=0,
            char_start=0,
            char_end=len(extracted_text),
            has_text_layer=True,
            ocr_applied=False,
        )
        db.add_all([artifact, page])
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save extracted document text") from None

    return DocumentExtractionResponse(
        document_id=document.id,
        status="extracted",
        character_count=len(extracted_text),
        byte_count=len(text_bytes),
        artifact_kind=ArtifactKind.TEXT.value,
        extracted_at=datetime.now(timezone.utc),
    )
