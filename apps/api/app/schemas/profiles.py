from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AnonymizationProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    version: int
    language: str
    confidence_threshold: float
    use_llm: bool
    llm_model: str | None
    is_system: bool
    entity_policy: dict[str, Any]
    created_at: datetime
    updated_at: datetime
