from datetime import datetime, timezone
from uuid import uuid4

from app.schemas.profiles import AnonymizationProfileResponse


def test_anonymization_profile_response_accepts_system_profile():
    now = datetime.now(timezone.utc)
    profile = AnonymizationProfileResponse(
        id=uuid4(),
        name="Profil standard",
        description="Profil système initial.",
        version=1,
        language="fr",
        confidence_threshold=0.7,
        use_llm=False,
        llm_model=None,
        is_system=True,
        entity_policy={},
        created_at=now,
        updated_at=now,
    )

    assert profile.name == "Profil standard"
    assert profile.is_system is True
    assert profile.entity_policy == {}
