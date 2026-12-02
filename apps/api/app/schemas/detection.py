from uuid import UUID

from pydantic import BaseModel


class EntityDetectionResponse(BaseModel):
    document_id: UUID
    status: str
    detected_count: int
    entities: list[dict]
