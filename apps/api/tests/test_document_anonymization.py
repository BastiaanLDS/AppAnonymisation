from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.domain.enums import EntityStatus
from app.services.document_anonymization import render_anonymized_text


def entity(start, end, surface, replacement, status=EntityStatus.ACCEPTED):
    return SimpleNamespace(
        id=uuid4(), char_start=start, char_end=end, surface_text=surface,
        replacement=replacement, status=status,
    )


def test_replaces_only_accepted_and_edited_spans() -> None:
    source = "Jean Dupont travaille chez Novalis."
    person = entity(0, 11, "Jean Dupont", "PERSONNE_001")
    company = entity(26, 33, "Novalis", "SOCIETE_001")
    pending = entity(0, 11, "Jean Dupont", None, EntityStatus.SUGGESTED)

    result = render_anonymized_text(source, [pending, company, person])

    assert result == "PERSONNE_001 travaille chez SOCIETE_001."


def test_rejects_stale_entity_offsets() -> None:
    with pytest.raises(ValueError, match="no longer matches"):
        render_anonymized_text(
            "Jean Dupont",
            [entity(0, 11, "Jean Dupont modifié", "PERSONNE_001")],
        )


def test_rejects_overlapping_entities() -> None:
    with pytest.raises(ValueError, match="Overlapping"):
        render_anonymized_text(
            "Jean Dupont",
            [
                entity(0, 11, "Jean Dupont", "PERSONNE_001"),
                entity(0, 4, "Jean", "PERSONNE_002"),
            ],
        )


def test_rejects_accepted_entity_without_replacement() -> None:
    with pytest.raises(ValueError, match="no pseudonym replacement"):
        render_anonymized_text(
            "Jean Dupont",
            [entity(0, 11, "Jean Dupont", None)],
        )
