from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.anonymization_profile import AnonymizationProfile
from app.models.user import User
from app.schemas.profiles import AnonymizationProfileResponse

router = APIRouter(prefix="/profiles", tags=["profiles"])


@router.get("", response_model=list[AnonymizationProfileResponse])
def list_profiles(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AnonymizationProfile]:
    return list(
        db.scalars(
            select(AnonymizationProfile).order_by(
                AnonymizationProfile.is_system.desc(),
                AnonymizationProfile.name,
            )
        ).all()
    )
