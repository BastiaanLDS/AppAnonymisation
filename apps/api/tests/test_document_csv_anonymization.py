import csv
import io
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.domain.enums import EntityStatus
from app.services.document_csv_anonymization import render_anonymized_csv
from app.services.document_extraction import extract_document_text
from app.services.pseudonymization import canonicalize_identity


def make_entity(source: str, extracted: str, replacement: str, status=EntityStatus.ACCEPTED, occurrence: int = 0):
    positions = [index for index in range(len(extracted)) if extracted.startswith(source, index)]
    start = positions[occurrence]
    return SimpleNamespace(
        id=uuid4(),
        char_start=start,
        char_end=start + len(source),
        surface_text=source,
        replacement=replacement,
        status=status,
    )


def test_anonymizes_csv_cells_and_preserves_accounting_structure():
    original = (
        "JournalCode;EcritureLib;CompAuxLib;Debit;Credit\r\n"
        "AC;Facture YouTrust;YouTrust SAS;1200,50;0\r\n"
        "AC;Paiement YouTrust;YouTrust SAS;0;1200,50\r\n"
    ).encode("utf-8")
    extracted = extract_document_text("fec.csv", original)
    entities = [
        make_entity("YouTrust", extracted, "SOCIETE_001", occurrence=0),
        make_entity("YouTrust SAS", extracted, "SOCIETE_001"),
        make_entity("YouTrust", extracted, "SOCIETE_001", occurrence=2),
    ]

    output, count = render_anonymized_csv(original, extracted, entities)
    rows = list(csv.reader(io.StringIO(output.decode("utf-8"), newline=""), delimiter=";"))

    assert count == 3
    assert len(rows) == 3
    assert all(len(row) == 5 for row in rows)
    assert rows[1][1] == "Facture SOCIETE_001"
    assert rows[1][2] == "SOCIETE_001"
    assert rows[2][1] == "Paiement SOCIETE_001"
    assert rows[1][3:] == ["1200,50", "0"]
    assert rows[2][3:] == ["0", "1200,50"]


def test_keeps_suggested_csv_entities_unchanged():
    original = b"Nom;Montant\nJean Dupont;100\n"
    extracted = extract_document_text("data.csv", original)
    entity = make_entity(
        "Jean Dupont", extracted, "PERSONNE_001", EntityStatus.SUGGESTED
    )

    output, count = render_anonymized_csv(original, extracted, [entity])

    assert count == 0
    assert b"Jean Dupont" in output


def test_preserves_utf8_bom_and_semicolon_delimiter():
    original = b"\xef\xbb\xbfNom;Montant\r\nJean Dupont;100\r\n"
    extracted = extract_document_text("data.csv", original)
    entity = make_entity("Jean Dupont", extracted, "PERSONNE_001")

    output, _ = render_anonymized_csv(original, extracted, [entity])

    assert output.startswith(b"\xef\xbb\xbf")
    assert b"Nom;Montant" in output
    assert b"PERSONNE_001;100" in output


def test_rejects_csv_when_extracted_text_is_stale():
    original = b"Nom;Montant\nJean Dupont;100\n"
    entity = SimpleNamespace(
        id=uuid4(),
        char_start=0,
        char_end=11,
        surface_text="Jean Dupont",
        replacement="PERSONNE_001",
        status=EntityStatus.ACCEPTED,
    )

    with pytest.raises(ValueError, match="no longer matches"):
        render_anonymized_csv(original, "Autre\ttexte", [entity])


def test_company_legal_form_variants_share_canonical_identity():
    assert canonicalize_identity("COMPANY_NAME", "YouTrust SAS") == canonicalize_identity(
        "COMPANY_NAME", "YouTrust"
    )
