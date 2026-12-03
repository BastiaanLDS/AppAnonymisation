from uuid import UUID

from pydantic import BaseModel


class PseudonymizedEntity(BaseModel):
    entity_id: UUID
    pseudonym: str


class PseudonymizationPreparationResponse(BaseModel):
    document_id: UUID
    prepared_count: int
    entities: list[PseudonymizedEntity]
    status: str
    note: str
