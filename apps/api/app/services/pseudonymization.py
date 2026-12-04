"""Project-scoped, consistent pseudonym allocation.

Only a keyed digest of the normalized source value is persisted. The original
value remains in the reviewed Entity record, not in the pseudonym dictionary.
"""
import hashlib
import hmac
import unicodedata
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.settings import get_settings
from app.models.project import Project
from app.models.pseudonym_entry import PseudonymEntry


ENTITY_PREFIXES = {
    "PERSON": "PERSONNE",
    "PERSONNE": "PERSONNE",
    "COMPANY_NAME": "SOCIETE",
    "SOCIETE": "SOCIETE",
    "POSTAL_ADDRESS": "ADRESSE",
    "ADDRESS": "ADRESSE",
    "ADRESSE": "ADRESSE",
    "IBAN": "IBAN",
    "SIREN": "SIREN",
    "SIRET": "SIRET",
    "VAT_NUMBER": "TVA",
    "TVA": "TVA",
    "EUID": "EUID",
    "RCS_NUMBER": "RCS",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "TELEPHONE",
    "EMPLOYEE_ID": "MATRICULE",
    "LOCATION": "LIEU",
}


def normalize_source_value(value: str) -> str:
    """Normalize equivalent spellings without retaining formatting noise."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A non-empty source value is required")
    normalized = unicodedata.normalize("NFC", value)
    return " ".join(normalized.casefold().split())


COMPANY_LEGAL_SUFFIXES = {
    "sas", "sasu", "sarl", "eurl", "sa", "s a", "snc", "sci",
    "scop", "selarl", "selas", "association", "asso",
}


def canonicalize_identity(entity_type: str, source_value: str) -> str:
    """Resolve common company-name variants to one project pseudonym key.

    Legal forms are excluded from the identity key, so e.g. 'YouTrust' and
    'YouTrust SAS' share a pseudonym. The original reviewed surface remains
    unchanged in the Entity record and in the output outside replaced spans.
    """
    normalized = normalize_source_value(source_value)
    if entity_type.strip().upper() == "COMPANY_NAME":
        words = normalized.split()
        if len(words) > 1 and words[-1].replace(".", "") in COMPANY_LEGAL_SUFFIXES:
            normalized = " ".join(words[:-1])
    return normalized


def _source_digest(entity_type: str, normalized_value: str, secret: str) -> str:
    """Return a purpose-separated HMAC; never use an unkeyed hash for names."""
    message = (
        "appanonym:pseudonym:v1:"
        + entity_type.strip().upper()
        + ":"
        + normalized_value
    ).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def pseudonym_prefix(entity_type: str) -> str:
    normalized_type = entity_type.strip().upper()
    return ENTITY_PREFIXES.get(normalized_type, normalized_type.replace("-", "_") or "ENTITE")


def allocate_pseudonym(
    db: Session,
    project_id: UUID,
    entity_type: str,
    source_value: str,
) -> str:
    """Return the same sequential pseudonym for a value throughout one project.

    Locking the project row serializes allocations for that project, preventing
    concurrent requests from assigning the same sequence number.
    The caller owns the transaction and must commit or roll it back.
    """
    normalized_type = entity_type.strip().upper()
    if not normalized_type:
        raise ValueError("An entity type is required")
    normalized_value = canonicalize_identity(normalized_type, source_value)
    secret = get_settings().jwt_secret
    digest = _source_digest(normalized_type, normalized_value, secret)

    project = db.scalar(
        select(Project).where(Project.id == project_id).with_for_update()
    )
    if project is None:
        raise ValueError("Project not found")

    existing = db.scalar(
        select(PseudonymEntry).where(
            PseudonymEntry.project_id == project_id,
            PseudonymEntry.entity_type == normalized_type,
            PseudonymEntry.normalized_hash == digest,
        )
    )
    if existing is not None:
        return existing.pseudonym

    current_count = db.scalar(
        select(func.count()).select_from(PseudonymEntry).where(
            PseudonymEntry.project_id == project_id,
            PseudonymEntry.entity_type == normalized_type,
        )
    ) or 0
    pseudonym = f"{pseudonym_prefix(normalized_type)}_{current_count + 1:03d}"
    db.add(
        PseudonymEntry(
            project_id=project_id,
            entity_type=normalized_type,
            normalized_hash=digest,
            pseudonym=pseudonym,
        )
    )
    db.flush()
    return pseudonym



def prepare_document_pseudonyms(db: Session, project_id: UUID, document_id: UUID) -> list[tuple[UUID, str]]:
    """Assign pseudonyms to accepted/edited entities in one project document.

    Suggested and rejected entities are deliberately excluded. The caller
    controls the transaction; assignments are stored on Entity.replacement.
    """
    from app.domain.enums import AnonymizationStrategy, EntityStatus
    from app.models.document import Document
    from app.models.entity import Entity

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
        raise ValueError("Document not found")

    entities = list(
        db.scalars(
            select(Entity)
            .where(
                Entity.document_id == document_id,
                Entity.status.in_([EntityStatus.ACCEPTED, EntityStatus.EDITED]),
            )
            .order_by(Entity.char_start, Entity.id)
            .with_for_update()
        ).all()
    )

    assignments: list[tuple[UUID, str]] = []
    for entity in entities:
        source_value = entity.normalized_value or entity.surface_text
        pseudonym = allocate_pseudonym(
            db,
            project_id,
            entity.entity_type,
            source_value,
        )
        entity.strategy = AnonymizationStrategy.PSEUDONYMIZE
        entity.replacement = pseudonym
        assignments.append((entity.id, pseudonym))
    db.flush()
    return assignments
