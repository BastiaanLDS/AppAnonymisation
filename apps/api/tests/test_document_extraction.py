from io import BytesIO

import pytest
from openpyxl import Workbook

from app.services.document_extraction import extract_document_text


def test_extracts_utf8_txt_with_bom() -> None:
    result = extract_document_text("identifiants.txt", b"\xef\xbb\xbfSoci\xc3\xa9t\xc3\xa9 Novalis Conseil")
    assert result == "Société Novalis Conseil"


def test_extracts_windows_1252_txt() -> None:
    result = extract_document_text("identifiants.txt", "Société Novalis Conseil".encode("cp1252"))
    assert result == "Société Novalis Conseil"


def test_extracts_semicolon_csv_and_preserves_cell_values() -> None:
    content = "Nom;Entreprise;Adresse\nJean Dupont;Novalis Conseil;7 rue des Lilas\n".encode("utf-8")
    result = extract_document_text("identifiants.csv", content)
    assert "Jean Dupont\tNovalis Conseil\t7 rue des Lilas" in result


def test_extracts_quoted_csv_cells_containing_delimiters() -> None:
    content = 'Nom;Entreprise\n"Jean;Dupont";"Novalis Conseil, SAS"\n'.encode("utf-8")
    result = extract_document_text("identifiants.csv", content)
    assert "Jean;Dupont\tNovalis Conseil, SAS" in result


def test_extracts_values_from_multiple_xlsx_sheets() -> None:
    workbook = Workbook()
    first = workbook.active
    first.title = "Clients"
    first.append(["Nom", "Entreprise"])
    first.append(["Jean Dupont", "Novalis Conseil"])
    second = workbook.create_sheet("Coordonnées")
    second.append(["Adresse"])
    second.append(["7 rue des Lilas"])
    buffer = BytesIO()
    workbook.save(buffer)

    result = extract_document_text("identifiants.xlsx", buffer.getvalue())
    assert "[Feuille : Clients]" in result
    assert "Jean Dupont\tNovalis Conseil" in result
    assert "[Feuille : Coordonnées]" in result
    assert "7 rue des Lilas" in result


def test_rejects_unsupported_document_format() -> None:
    with pytest.raises(ValueError, match="Unsupported document format"):
        extract_document_text("document.pdf", b"not a pdf")


def test_rejects_empty_extracted_content() -> None:
    with pytest.raises(ValueError, match="No text content"):
        extract_document_text("document.txt", b" \n\t ")
