import pytest
from pydantic import ValidationError

from app.schemas.entity_reviews import EntityReviewCreate


def test_reviewer_can_approve_or_reject_entity() -> None:
    assert EntityReviewCreate(action="approve").action == "approve"
    assert EntityReviewCreate(action="reject", comment="Not a personal datum").action == "reject"


def test_reviewer_can_add_a_comment() -> None:
    payload = EntityReviewCreate(action="comment", comment="Please verify the spelling.")
    assert payload.comment == "Please verify the spelling."


def test_comment_action_requires_non_empty_comment() -> None:
    with pytest.raises(ValidationError):
        EntityReviewCreate(action="comment", comment="   ")


def test_correction_proposal_requires_at_least_one_proposed_value() -> None:
    with pytest.raises(ValidationError):
        EntityReviewCreate(action="propose_correction")


def test_correction_proposal_keeps_proposed_values_separate() -> None:
    payload = EntityReviewCreate(
        action="propose_correction",
        proposed_surface_text="Jean Dupont",
        proposed_entity_type="PERSON",
        comment="Corrected spelling.",
    )
    assert payload.proposed_surface_text == "Jean Dupont"
    assert payload.proposed_entity_type == "PERSON"
    assert payload.action == "propose_correction"


@pytest.mark.parametrize(
    "strategy",
    ["redact", "pseudonymize", "mask", "generalize"],
)
def test_correction_accepts_supported_anonymization_strategies(strategy: str) -> None:
    payload = EntityReviewCreate(
        action="propose_correction",
        proposed_strategy=strategy,
    )
    assert payload.proposed_strategy == strategy


def test_correction_rejects_unknown_anonymization_strategy() -> None:
    with pytest.raises(ValidationError):
        EntityReviewCreate(action="propose_correction", proposed_strategy="encrypt")


def test_non_correction_action_cannot_contain_proposed_values() -> None:
    with pytest.raises(ValidationError):
        EntityReviewCreate(action="approve", proposed_surface_text="Changed value")


def test_entity_identity_key_groups_case_and_whitespace_variants() -> None:
    from app.api.routes.entity_reviews import _entity_identity_key

    assert _entity_identity_key("  Jean   DUPONT ") == _entity_identity_key("jean dupont")


def test_entity_identity_key_normalizes_compatibility_characters() -> None:
    from app.api.routes.entity_reviews import _entity_identity_key

    assert _entity_identity_key("SociétéＡ") == _entity_identity_key("SociétéA")
