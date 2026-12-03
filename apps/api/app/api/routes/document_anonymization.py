from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.models.project_member import ProjectMember
from app.schemas.pseudonymization import (
    PseudonymizationPreparationResponse,
    PseudonymizedEntity,
)
from app.services.pseudonymization import prepare_document_pseudonyms

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["anonymization"])


@router.post(
    "/{document_id}/prepare-anonymization",
    response_model=PseudonymizationPreparationResponse,
)
def prepare_document_anonymization(
    project_id: UUID,
    document_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> PseudonymizationPreparationResponse:
    try:
        assignments = prepare_document_pseudonyms(db, project_id, document_id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        if str(exc) == "Document not found":
            raise HTTPException(status_code=404, detail=str(exc)) from None
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except Exception:
        db.rollback()
        raise

    return PseudonymizationPreparationResponse(
        document_id=document_id,
        prepared_count=len(assignments),
        entities=[
            PseudonymizedEntity(entity_id=entity_id, pseudonym=pseudonym)
            for entity_id, pseudonym in assignments
        ],
        status="prepared",
        note="Pseudonym assignments are prepared; the source document has not yet been rewritten.",
    )
