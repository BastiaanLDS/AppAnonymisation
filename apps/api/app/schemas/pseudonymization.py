from datetime import datetime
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


class AnonymizedTextResponse(BaseModel):
    document_id: UUID
    status: str
    artifact_kind: str
    filename: str
    replaced_entity_count: int
    byte_count: int
    version: int
    created_at: datetime


class AnonymizedTextVersion(BaseModel):
    version: int
    filename: str
    checksum_sha256: str
    byte_count: int
    created_at: datetime


class AnonymizedTextVersionsResponse(BaseModel):
    document_id: UUID
    versions: list[AnonymizedTextVersion]
    latest_version: int | None
