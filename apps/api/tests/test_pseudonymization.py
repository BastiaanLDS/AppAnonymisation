import pytest

from app.services.pseudonymization import (
    _source_digest,
    normalize_source_value,
    pseudonym_prefix,
)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("  Élodie   Martin ", "élodie martin"),
        ("ÉLODIE MARTIN", "élodie martin"),
        ("Société\tMartin", "société martin"),
    ],
)
def test_normalize_source_value(source: str, expected: str) -> None:
    assert normalize_source_value(source) == expected


def test_normalization_rejects_empty_values() -> None:
    with pytest.raises(ValueError):
        normalize_source_value("   ")


def test_source_digest_is_keyed_and_type_scoped() -> None:
    value = normalize_source_value("Élodie Martin")
    first = _source_digest("PERSON", value, "a" * 32)
    assert first == _source_digest("PERSON", value, "a" * 32)
    assert first != _source_digest("PERSON", value, "b" * 32)
    assert first != _source_digest("COMPANY_NAME", value, "a" * 32)
    assert "élodie" not in first


@pytest.mark.parametrize(
    ("entity_type", "expected"),
    [
        ("PERSON", "PERSONNE"),
        ("COMPANY_NAME", "SOCIETE"),
        ("POSTAL_ADDRESS", "ADRESSE"),
        ("IBAN", "IBAN"),
        ("SIREN", "SIREN"),
        ("VAT_NUMBER", "TVA"),
        ("EMAIL_ADDRESS", "EMAIL"),
        ("PHONE_NUMBER", "TELEPHONE"),
    ],
)
def test_pseudonym_prefixes(entity_type: str, expected: str) -> None:
    assert pseudonym_prefix(entity_type) == expected


def test_unknown_entity_type_gets_a_safe_generic_prefix() -> None:
    assert pseudonym_prefix("CUSTOM-ID") == "CUSTOM_ID"
