from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.domain.enums import AnonymizationStrategy, EntitySource, EntityStatus


class ProjectEntityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    document_filename: str
    page_number: int
    char_start: int
    char_end: int
    surface_text: str
    normalized_value: str | None
    entity_type: str
    confidence: float
    source: EntitySource
    recognizer: str | None
    status: EntityStatus
    strategy: AnonymizationStrategy | None
    replacement: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class ProjectEntityListResponse(BaseModel):
    items: list[ProjectEntityResponse]
    total: int
    limit: int
    offset: int
