from datetime import datetime, timezone
import unicodedata
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.domain.enums import AnonymizationStrategy, ArtifactKind, EntityStatus
from app.models.document import Document
from app.models.document_artifact import DocumentArtifact
from app.models.entity import Entity
from app.models.entity_review import EntityReview
from app.models.project_member import ProjectMember
from app.services.object_storage import download_artifact
from app.schemas.entity_reviews import (
    EntityReviewCreate,
    EntityReviewCreatedResponse,
    EntityReviewEntityResponse,
    EntityReviewResponse,
)

router = APIRouter(
    prefix="/projects/{project_id}/entities/{entity_id}/reviews",
    tags=["entity reviews"],
)


def _get_project_entity(
    db: Session,
    project_id: UUID,
    entity_id: UUID,
    *,
    lock: bool = False,
) -> Entity:
    statement = (
        select(Entity)
        .join(Document, Document.id == Entity.document_id)
        .where(
            Entity.id == entity_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    )
    if lock:
        statement = statement.with_for_update()
    entity = db.scalar(statement)
    if entity is None:
        raise HTTPException(status_code=404, detail="Entity not found")
    return entity


def _entity_identity_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return " ".join(normalized.casefold().split())


def _verify_entity_matches_extracted_text(db: Session, entity: Entity) -> None:
    text_artifact = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.document_id == entity.document_id,
            DocumentArtifact.kind == ArtifactKind.TEXT,
        )
    )
    if text_artifact is None:
        raise HTTPException(
            status_code=409,
            detail="Extracted document text is unavailable; extract the document again before reviewing",
        )
    try:
        extracted_text = download_artifact(text_artifact.storage_key).decode("utf-8")
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Unable to verify the entity against extracted document text",
        ) from None
    if (
        entity.char_start < 0
        or entity.char_end <= entity.char_start
        or entity.char_end > len(extracted_text)
        or extracted_text[entity.char_start:entity.char_end] != entity.surface_text
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Entity {entity.id} no longer matches the extracted text. "
                "Reset detections, re-extract the document, and run detection again."
            ),
        )


def _entity_response(entity: Entity) -> EntityReviewEntityResponse:
    return EntityReviewEntityResponse(
        id=entity.id,
        status=entity.status.value,
        surface_text=entity.surface_text,
        entity_type=entity.entity_type,
        normalized_value=entity.normalized_value,
        strategy=entity.strategy.value if entity.strategy else None,
        replacement=entity.replacement,
        reviewed_by=entity.reviewed_by,
        reviewed_at=entity.reviewed_at,
    )


@router.get("", response_model=list[EntityReviewResponse])
def list_entity_reviews(
    project_id: UUID,
    entity_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[EntityReview]:
    _get_project_entity(db, project_id, entity_id)
    return list(
        db.scalars(
            select(EntityReview)
            .where(EntityReview.entity_id == entity_id)
            .order_by(EntityReview.created_at, EntityReview.id)
        ).all()
    )


@router.post(
    "",
    response_model=EntityReviewCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_entity_review(
    project_id: UUID,
    entity_id: UUID,
    payload: EntityReviewCreate,
    membership: Annotated[ProjectMember, Depends(require_project_role("reviewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> EntityReviewCreatedResponse:
    entity = _get_project_entity(db, project_id, entity_id, lock=True)
    now = datetime.now(timezone.utc)

    if payload.action in {"approve", "reject"}:
        # A decision applies to every occurrence of the same entity in this
        # document. Keep distinct entity types separate (e.g. PERSON vs ORG).
        candidates = list(
            db.scalars(
                select(Entity)
                .where(Entity.document_id == entity.document_id)
                .with_for_update()
            ).all()
        )
        matching_entities = [
            candidate
            for candidate in candidates
            if candidate.entity_type == entity.entity_type
            and _entity_identity_key(candidate.surface_text) == _entity_identity_key(entity.surface_text)
        ]
        if payload.action == "approve":
            # Never partially approve a group if one occurrence is stale.
            for candidate in matching_entities:
                _verify_entity_matches_extracted_text(db, candidate)

        target_status = (
            EntityStatus.ACCEPTED
            if payload.action == "approve"
            else EntityStatus.REJECTED
        )
        for candidate in matching_entities:
            candidate.status = target_status
            candidate.reviewed_by = membership.user_id
            candidate.reviewed_at = now
            db.add(
                EntityReview(
                    entity_id=candidate.id,
                    actor_id=membership.user_id,
                    action=payload.action,
                    comment=payload.comment,
                )
            )
        db.commit()
        db.refresh(entity)
        latest_review = db.scalar(
            select(EntityReview)
            .where(EntityReview.entity_id == entity.id)
            .order_by(EntityReview.created_at.desc(), EntityReview.id.desc())
            .limit(1)
        )
        return EntityReviewCreatedResponse(
            review=EntityReviewResponse.model_validate(latest_review),
            entity=_entity_response(entity),
        )
    elif payload.action == "propose_correction":
        if entity.status != EntityStatus.SUGGESTED:
            raise HTTPException(
                status_code=409,
                detail="Corrections can only be proposed for suggested entities",
            )

    review = EntityReview(
        entity_id=entity.id,
        actor_id=membership.user_id,
        action=payload.action,
        comment=payload.comment,
        proposed_surface_text=payload.proposed_surface_text,
        proposed_entity_type=payload.proposed_entity_type,
        proposed_normalized_value=payload.proposed_normalized_value,
        proposed_strategy=payload.proposed_strategy,
        proposed_replacement=payload.proposed_replacement,
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    db.refresh(entity)
    return EntityReviewCreatedResponse(
        review=EntityReviewResponse.model_validate(review),
        entity=_entity_response(entity),
    )


@router.post(
    "/{review_id}/apply",
    response_model=EntityReviewCreatedResponse,
)
def apply_entity_correction(
    project_id: UUID,
    entity_id: UUID,
    review_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> EntityReviewCreatedResponse:
    entity = _get_project_entity(db, project_id, entity_id, lock=True)
    review = db.scalar(
        select(EntityReview)
        .where(
            EntityReview.id == review_id,
            EntityReview.entity_id == entity_id,
        )
        .with_for_update()
    )
    if review is None:
        raise HTTPException(status_code=404, detail="Correction proposal not found")
    if review.action != "propose_correction":
        raise HTTPException(status_code=409, detail="This review is not a correction proposal")
    if review.applied_at is not None or review.rejected_at is not None:
        raise HTTPException(status_code=409, detail="Correction proposal already has a decision")
    if entity.status != EntityStatus.SUGGESTED:
        raise HTTPException(
            status_code=409,
            detail="Only suggested entities can receive a correction",
        )

    if review.proposed_surface_text is not None:
        # Keep surface_text and offsets anchored to the immutable extracted
        # source. A correction is the corrected semantic/normalized value,
        # not a replacement of the characters at the original source span.
        # The CSV/XLSX renderers need the original span to locate the cell.
        _verify_entity_matches_extracted_text(db, entity)
        entity.normalized_value = review.proposed_surface_text.strip()
    if review.proposed_entity_type is not None:
        entity.entity_type = review.proposed_entity_type
    if review.proposed_normalized_value is not None:
        entity.normalized_value = review.proposed_normalized_value
    if review.proposed_strategy is not None:
        entity.strategy = AnonymizationStrategy(review.proposed_strategy)
    if review.proposed_replacement is not None:
        entity.replacement = review.proposed_replacement

    now = datetime.now(timezone.utc)
    # Applying a correction proposal is an accepted review decision. The
    # entity remains eligible for anonymization, while its source span stays
    # unchanged for safe CSV/XLSX replacement.
    entity.status = EntityStatus.ACCEPTED
    entity.reviewed_by = membership.user_id
    entity.reviewed_at = now
    review.applied_by = membership.user_id
    review.applied_at = now

    db.commit()
    db.refresh(review)
    db.refresh(entity)
    return EntityReviewCreatedResponse(
        review=EntityReviewResponse.model_validate(review),
        entity=_entity_response(entity),
    )


@router.post(
    "/{review_id}/reject-correction",
    response_model=EntityReviewCreatedResponse,
)
def reject_entity_correction(
    project_id: UUID,
    entity_id: UUID,
    review_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> EntityReviewCreatedResponse:
    entity = _get_project_entity(db, project_id, entity_id, lock=True)
    review = db.scalar(
        select(EntityReview).where(
            EntityReview.id == review_id, EntityReview.entity_id == entity_id,
        ).with_for_update()
    )
    if review is None:
        raise HTTPException(status_code=404, detail="Correction proposal not found")
    if review.action != "propose_correction":
        raise HTTPException(status_code=409, detail="This review is not a correction proposal")
    if review.applied_at is not None or review.rejected_at is not None:
        raise HTTPException(status_code=409, detail="Correction proposal already has a decision")
    if entity.status != EntityStatus.SUGGESTED:
        raise HTTPException(status_code=409, detail="Only suggested entities can receive a correction decision")

    now = datetime.now(timezone.utc)
    # A rejection is recorded on the proposal only: original entity values and
    # extracted source offsets remain untouched.
    review.rejected_by = membership.user_id
    review.rejected_at = now
    db.commit()
    db.refresh(review)
    db.refresh(entity)
    return EntityReviewCreatedResponse(
        review=EntityReviewResponse.model_validate(review),
        entity=_entity_response(entity),
    )
