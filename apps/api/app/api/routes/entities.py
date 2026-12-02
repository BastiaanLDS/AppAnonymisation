from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.domain.enums import EntityStatus
from app.models.document import Document
from app.models.entity import Entity
from app.models.project_member import ProjectMember
from app.schemas.entities import ProjectEntityListResponse, ProjectEntityResponse

router = APIRouter(prefix="/projects/{project_id}/entities", tags=["entities"])


@router.get("", response_model=ProjectEntityListResponse)
def list_project_entities(
    project_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
    entity_status: EntityStatus | None = Query(default=None, alias="status"),
    document_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ProjectEntityListResponse:
    filters = [
        Document.project_id == project_id,
        Document.deleted_at.is_(None),
    ]
    if entity_status is not None:
        filters.append(Entity.status == entity_status)
    if document_id is not None:
        filters.append(Entity.document_id == document_id)

    base = select(Entity).join(Document, Document.id == Entity.document_id).where(*filters)
    total = db.scalar(
        select(func.count()).select_from(Entity).join(
            Document, Document.id == Entity.document_id
        ).where(*filters)
    ) or 0
    entities = list(
        db.scalars(
            base.order_by(Entity.created_at, Entity.id).limit(limit).offset(offset)
        ).all()
    )

    items = []
    for entity in entities:
        document = db.get(Document, entity.document_id)
        items.append(
            ProjectEntityResponse(
                id=entity.id,
                document_id=entity.document_id,
                document_filename=document.original_filename,
                page_number=entity.page_number,
                char_start=entity.char_start,
                char_end=entity.char_end,
                surface_text=entity.surface_text,
                normalized_value=entity.normalized_value,
                entity_type=entity.entity_type,
                confidence=entity.confidence,
                source=entity.source,
                recognizer=entity.recognizer,
                status=entity.status,
                strategy=entity.strategy,
                replacement=entity.replacement,
                reviewed_by=entity.reviewed_by,
                reviewed_at=entity.reviewed_at,
                created_at=entity.created_at,
            )
        )
    return ProjectEntityListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{entity_id}", response_model=ProjectEntityResponse)
def get_project_entity(
    project_id: UUID,
    entity_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectEntityResponse:
    row = db.execute(
        select(Entity, Document.original_filename)
        .join(Document, Document.id == Entity.document_id)
        .where(
            Entity.id == entity_id,
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
    ).first()
    if row is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Entity not found")
    entity, filename = row
    return ProjectEntityResponse(
        id=entity.id,
        document_id=entity.document_id,
        document_filename=filename,
        page_number=entity.page_number,
        char_start=entity.char_start,
        char_end=entity.char_end,
        surface_text=entity.surface_text,
        normalized_value=entity.normalized_value,
        entity_type=entity.entity_type,
        confidence=entity.confidence,
        source=entity.source,
        recognizer=entity.recognizer,
        status=entity.status,
        strategy=entity.strategy,
        replacement=entity.replacement,
        reviewed_by=entity.reviewed_by,
        reviewed_at=entity.reviewed_at,
        created_at=entity.created_at,
    )
