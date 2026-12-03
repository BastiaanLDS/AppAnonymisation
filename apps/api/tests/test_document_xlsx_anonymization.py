from copy import copy
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from openpyxl import Workbook, load_workbook

from app.domain.enums import EntityStatus
from app.services.document_extraction import extract_document_text
from app.services.document_xlsx_anonymization import render_anonymized_xlsx


def _entity(source, surface, replacement, status=EntityStatus.ACCEPTED):
    start = source.index(surface)
    return SimpleNamespace(
        id=uuid4(),
        char_start=start,
        char_end=start + len(surface),
        surface_text=surface,
        replacement=replacement,
        status=status,
    )


def _workbook_bytes():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Balance"
    sheet.append(["Compte", "Libellé", "Débit", "Crédit", "Contact", "Fournisseur"])
    sheet.append(["401000", "FOURNITURES", 1250.50, 0, "JEAN DUPONT", "NOVALIS CONSEIL"])
    header_font = copy(sheet["A1"].font)
    header_font.bold = True
    sheet["A1"].font = header_font
    sheet["C2"].number_format = '#,##0.00 €'
    sheet["G1"] = "Référence"
    sheet["G2"] = "FAC-2026-001"
    sheet.merge_cells("A4:B4")
    sheet["A4"] = "SOCIÉTÉ NOVALIS"
    sheet.freeze_panes = "A2"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_anonymizes_only_reviewed_text_cells_and_preserves_workbook_structure():
    original = _workbook_bytes()
    extracted = extract_document_text("balance.xlsx", original)
    entities = [
        _entity(extracted, "JEAN DUPONT", "PERSONNE_001"),
        _entity(extracted, "NOVALIS CONSEIL", "SOCIETE_001"),
        _entity(extracted, "SOCIÉTÉ NOVALIS", "SOCIETE_002"),
    ]

    output, replaced_count = render_anonymized_xlsx(original, extracted, entities)

    assert replaced_count == 3
    result = load_workbook(BytesIO(output), data_only=False)
    sheet = result["Balance"]
    assert sheet["E2"].value == "PERSONNE_001"
    assert sheet["F2"].value == "SOCIETE_001"
    assert sheet["A4"].value == "SOCIETE_002"
    assert sheet["A2"].value == "401000"
    assert sheet["B2"].value == "FOURNITURES"
    assert sheet["C2"].value == 1250.50
    assert sheet["D2"].value == 0
    assert sheet["G2"].value == "FAC-2026-001"
    assert sheet["C2"].number_format == '#,##0.00 €'
    assert sheet["A1"].font.bold is True
    assert "A4:B4" in {str(item) for item in sheet.merged_cells.ranges}
    assert sheet.freeze_panes == "A2"
    assert result.sheetnames == ["Balance"]


def test_rejects_stale_xlsx_extraction():
    original = _workbook_bytes()
    extracted = extract_document_text("balance.xlsx", original)
    entity = _entity(extracted, "JEAN DUPONT", "PERSONNE_001")

    with pytest.raises(ValueError, match="no longer matches"):
        render_anonymized_xlsx(original, extracted.replace("JEAN DUPONT", "PAUL DURAND"), [entity])


def test_ignores_suggested_entities_and_preserves_original_bytes_semantics():
    original = _workbook_bytes()
    extracted = extract_document_text("balance.xlsx", original)
    pending = _entity(
        extracted, "JEAN DUPONT", None, status=EntityStatus.SUGGESTED
    )

    output, replaced_count = render_anonymized_xlsx(original, extracted, [pending])

    assert replaced_count == 0
    result = load_workbook(BytesIO(output), data_only=False)
    assert result["Balance"]["E2"].value == "JEAN DUPONT"


def test_rejects_entity_that_crosses_cell_boundary():
    original = _workbook_bytes()
    extracted = extract_document_text("balance.xlsx", original)
    start = extracted.index("JEAN DUPONT")
    cross_cell = SimpleNamespace(
        id=uuid4(),
        char_start=start,
        char_end=extracted.index("NOVALIS CONSEIL") + len("NOVALIS CONSEIL"),
        surface_text=extracted[start:extracted.index("NOVALIS CONSEIL") + len("NOVALIS CONSEIL")],
        replacement="IDENTITE_001",
        status=EntityStatus.ACCEPTED,
    )

    with pytest.raises(ValueError, match="single XLSX cell"):
        render_anonymized_xlsx(original, extracted, [cross_cell])


def test_anonymizes_entities_across_multiple_sheets_without_changing_sheet_order():
    workbook = Workbook()
    first = workbook.active
    first.title = "Synthèse"
    first.append(["Contact", "Montant"])
    first.append(["ALICE MARTIN", 250])
    second = workbook.create_sheet("Détails")
    second.append(["Responsable"])
    second.append(["PAUL DURAND"])
    output = BytesIO()
    workbook.save(output)
    original = output.getvalue()
    extracted = extract_document_text("multi.xlsx", original)
    entities = [
        _entity(extracted, "ALICE MARTIN", "PERSONNE_001"),
        _entity(extracted, "PAUL DURAND", "PERSONNE_002"),
    ]

    anonymized, replaced_count = render_anonymized_xlsx(original, extracted, entities)

    result = load_workbook(BytesIO(anonymized), data_only=False)
    assert replaced_count == 2
    assert result.sheetnames == ["Synthèse", "Détails"]
    assert result["Synthèse"]["A2"].value == "PERSONNE_001"
    assert result["Détails"]["A2"].value == "PERSONNE_002"
    assert result["Synthèse"]["B2"].value == 250


def test_preserves_formula_cells_while_anonymizing_text_cells():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Calcul"
    sheet["A1"] = "JEAN DUPONT"
    sheet["B1"] = "=1+2"
    sheet["C1"] = "Donnée"
    output = BytesIO()
    workbook.save(output)
    original = output.getvalue()
    extracted = extract_document_text("formules.xlsx", original)
    entity = _entity(extracted, "JEAN DUPONT", "PERSONNE_001")

    anonymized, replaced_count = render_anonymized_xlsx(original, extracted, [entity])

    result = load_workbook(BytesIO(anonymized), data_only=False)
    assert replaced_count == 1
    assert result["Calcul"]["A1"].value == "PERSONNE_001"
    assert result["Calcul"]["B1"].value == "=1+2"
    assert result["Calcul"]["C1"].value == "Donnée"
