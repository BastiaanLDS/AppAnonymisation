from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.domain.enums import BatchStatus, DocumentStatus


class UploadedDocumentResponse(BaseModel):
    id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    checksum_sha256: str
    status: DocumentStatus
    created_at: datetime


class BatchUploadResponse(BaseModel):
    batch_id: UUID
    status: BatchStatus
    document_count: int
    documents: list[UploadedDocumentResponse]
