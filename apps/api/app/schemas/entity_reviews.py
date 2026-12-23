from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


ReviewAction = Literal["approve", "reject", "propose_correction", "comment"]
AnonymizationStrategyValue = Literal["redact", "pseudonymize", "mask", "generalize"]


class EntityReviewCreate(BaseModel):
    action: ReviewAction
    comment: str | None = Field(default=None, max_length=10000)
    proposed_surface_text: str | None = Field(default=None, min_length=1, max_length=10000)
    proposed_entity_type: str | None = Field(default=None, min_length=1, max_length=64)
    proposed_normalized_value: str | None = Field(default=None, max_length=10000)
    proposed_strategy: AnonymizationStrategyValue | None = None
    proposed_replacement: str | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def validate_action_payload(self):
        correction_fields = (
            self.proposed_surface_text,
            self.proposed_entity_type,
            self.proposed_normalized_value,
            self.proposed_strategy,
            self.proposed_replacement,
        )
        if self.action == "propose_correction" and not any(
            value is not None for value in correction_fields
        ):
            raise ValueError("A correction proposal must contain at least one proposed value")
        if self.action != "propose_correction" and any(
            value is not None for value in correction_fields
        ):
            raise ValueError("Proposed values are only valid for propose_correction")
        if self.action == "comment" and not (self.comment and self.comment.strip()):
            raise ValueError("A comment action requires a non-empty comment")
        if self.comment is not None:
            self.comment = self.comment.strip() or None
        return self


class EntityReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    entity_id: UUID
    actor_id: UUID
    action: str
    comment: str | None
    proposed_surface_text: str | None
    proposed_entity_type: str | None
    proposed_normalized_value: str | None
    proposed_strategy: str | None
    proposed_replacement: str | None
    applied_by: UUID | None
    applied_at: datetime | None
    rejected_by: UUID | None
    rejected_at: datetime | None
    created_at: datetime


class EntityReviewEntityResponse(BaseModel):
    id: UUID
    status: str
    surface_text: str
    entity_type: str
    normalized_value: str | None
    strategy: str | None
    replacement: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None


class EntityReviewCreatedResponse(BaseModel):
    review: EntityReviewResponse
    entity: EntityReviewEntityResponse
