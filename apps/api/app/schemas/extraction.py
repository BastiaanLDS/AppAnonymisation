from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class DocumentExtractionResponse(BaseModel):
    document_id: UUID
    status: str
    character_count: int
    byte_count: int
    artifact_kind: str
    extracted_at: datetime
