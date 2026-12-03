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



def test_xlsx_balance_extracts_headers_and_preserves_uppercase_entities_without_header_false_positives(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Balance générale"
    sheet.append([
        "NUMÉRO DE COMPTE",
        "INTITULÉ",
        "SOLDE",
        "CRÉDIT",
        "REPORT A",
        "NOM DU CONTACT",
        "FOURNISSEUR",
    ])
    sheet.append([
        "401000",
        "FOURNITURES DE BUREAU",
        1250.00,
        0,
        0,
        "JEAN DUPONT",
        "YOUTRUST",
    ])
    sheet.append([
        "411000",
        "PRESTATION DE CONSEIL",
        0,
        2400.00,
        0,
        "ÉLODIE MARTIN",
        "GROUPE SANTÉ BOURGOGNE",
    ])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("balance_generale.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("SOLDE", "ORG"),
                ("CRÉDIT", "ORG"),
                ("REPORT A", "ORG"),
                ("FOURNITURES DE BUREAU", "ORG"),
                ("PRESTATION DE CONSEIL", "ORG"),
                ("JEAN DUPONT", "PER"),
                ("YOUTRUST", "ORG"),
                ("ÉLODIE MARTIN", "PER"),
                ("GROUPE SANTÉ BOURGOGNE", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert "[Feuille : Balance générale]" in extracted
    assert ("PERSON", "JEAN DUPONT") in values
    assert ("COMPANY_NAME", "YOUTRUST") in values
    assert ("PERSON", "ÉLODIE MARTIN") in values
    assert ("COMPANY_NAME", "GROUPE SANTÉ BOURGOGNE") in values
    assert not any(
        item.text in {
            "SOLDE", "CRÉDIT", "REPORT A",
            "FOURNITURES DE BUREAU", "PRESTATION DE CONSEIL",
        }
        for item in results
    )
    assert all(extracted[item.start:item.end] == item.text for item in results)
    assert not any(
        item.entity_type in {"PERSON", "COMPANY_NAME"}
        and item.text in {"401000", "1250.0", "2400.0", "FOURNITURES DE BUREAU"}
        for item in results
    )


def test_xlsx_balance_handles_varied_headers_and_internal_blank_columns(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    first = workbook.active
    first.title = "Tiers"
    first.append(["SITUATION DES TIERS"])
    first.append(["CODE", None, "LIBELLÉ DU TIERS", "MONTANT"])
    first.append(["401000", None, "ATELIER NOVALIS", 3200.00])
    first.append(["402000", None, "CABINET ORION", 1700.00])

    second = workbook.create_sheet("Contacts")
    second.append(["IDENTIFIANT", "CONTACT", "ORGANISATION"])
    second.append(["C-001", "PAUL DURAND", "DELTA CONSEIL"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("balance_tiers.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("CODE", "ORG"),
                ("LIBELLÉ DU TIERS", "ORG"),
                ("MONTANT", "ORG"),
                ("IDENTIFIANT", "ORG"),
                ("CONTACT", "ORG"),
                ("ORGANISATION", "ORG"),
                ("ATELIER NOVALIS", "ORG"),
                ("CABINET ORION", "ORG"),
                ("PAUL DURAND", "PER"),
                ("DELTA CONSEIL", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("COMPANY_NAME", "ATELIER NOVALIS") in values
    assert ("COMPANY_NAME", "CABINET ORION") in values
    assert ("PERSON", "PAUL DURAND") in values
    assert ("COMPANY_NAME", "DELTA CONSEIL") in values
    assert not any(
        item.text in {
            "CODE", "LIBELLÉ DU TIERS", "MONTANT",
            "IDENTIFIANT", "CONTACT", "ORGANISATION",
        }
        for item in results
    )
    assert all(extracted[item.start:item.end] == item.text for item in results)


def test_xlsx_balance_ignores_headers_in_multiple_tables_on_same_sheet(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Synthèse"
    sheet.append(["CODE", "LIBELLÉ", "SOLDE"])
    sheet.append(["401000", "FOURNITURES", 1250.00])
    sheet.append(["Détail des contacts"])
    sheet.append(["RÉFÉRENCE", "NOM DU CONTACT", "SOCIÉTÉ"])
    sheet.append(["C-10", "MARIE LENOIR", "ATLAS NUMÉRIQUE"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("balance_multi_tableaux.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("CODE", "ORG"),
                ("LIBELLÉ", "ORG"),
                ("SOLDE", "ORG"),
                ("FOURNITURES", "ORG"),
                ("RÉFÉRENCE", "ORG"),
                ("NOM DU CONTACT", "ORG"),
                ("SOCIÉTÉ", "ORG"),
                ("MARIE LENOIR", "PER"),
                ("ATLAS NUMÉRIQUE", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("PERSON", "MARIE LENOIR") in values
    assert ("COMPANY_NAME", "ATLAS NUMÉRIQUE") in values
    assert not any(
        item.text in {
            "CODE", "LIBELLÉ", "SOLDE", "RÉFÉRENCE",
            "NOM DU CONTACT", "SOCIÉTÉ",
        }
        for item in results
    )
    assert all(extracted[item.start:item.end] == item.text for item in results)




def test_xlsx_balance_ignores_additional_accounting_columns_and_keeps_identity_columns(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Mouvements"
    sheet.append([
        "DATE",
        "JOURNAL",
        "NUMÉRO DE PIÈCE",
        "MOUVEMENT",
        "SOLDE DÉBITEUR",
        "SOLDE CRÉDITEUR",
        "NOM DU CONTACT",
        "FOURNISSEUR",
    ])
    sheet.append([
        "2026-01-31",
        "OD",
        "FAC-2026-001",
        "OPÉRATIONS DIVERSES",
        0,
        1250.00,
        "JEAN DUPONT",
        "YOUTRUST",
    ])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("mouvements_comptables.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("2026-01-31", "ORG"),
                ("OD", "ORG"),
                ("FAC-2026-001", "ORG"),
                ("OPÉRATIONS DIVERSES", "ORG"),
                ("JEAN DUPONT", "PER"),
                ("YOUTRUST", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("PERSON", "JEAN DUPONT") in values
    assert ("COMPANY_NAME", "YOUTRUST") in values
    assert not any(
        item.text in {
            "2026-01-31", "OD", "FAC-2026-001", "OPÉRATIONS DIVERSES",
        }
        for item in results
    )
    assert all(extracted[item.start:item.end] == item.text for item in results)



def test_xlsx_balance_handles_unusual_accounting_headers_without_losing_identity_columns(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Écritures"
    sheet.append([
        "DATE COMPTABLE",
        "CODE JRNL",
        "LIBELLÉ ÉCRITURE",
        "N° COMPTE",
        "NOM DU TIERS",
        "CONTACT",
    ])
    sheet.append([
        "31/01/2026",
        "ACH",
        "RÈGLEMENT FOURNITURES",
        "401000",
        "ALPHA SERVICES",
        "CLAIRE MOREAU",
    ])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("ecritures_headers_atypiques.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("31/01/2026", "ORG"),
                ("ACH", "ORG"),
                ("RÈGLEMENT FOURNITURES", "ORG"),
                ("401000", "ORG"),
                ("ALPHA SERVICES", "ORG"),
                ("CLAIRE MOREAU", "PER"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("COMPANY_NAME", "ALPHA SERVICES") in values
    assert ("PERSON", "CLAIRE MOREAU") in values
    assert not any(
        item.text in {"31/01/2026", "ACH", "RÈGLEMENT FOURNITURES", "401000"}
        for item in results
    )
    assert all(extracted[item.start:item.end] == item.text for item in results)


def test_xlsx_balance_keeps_identity_values_in_ambiguous_uppercase_columns(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tiers"
    sheet.append(["CODE", "NOM DU TIERS", "CONTACT", "LIBELLÉ"])
    sheet.append(["T-001", "GROUPE HORIZON", "PAUL DURAND", "FOURNITURES"])
    sheet.append(["T-002", "ORION CONSEIL", "MARIE LENOIR", "PRESTATIONS"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("tiers_colonnes_ambigues.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("CODE", "ORG"),
                ("NOM DU TIERS", "ORG"),
                ("CONTACT", "ORG"),
                ("LIBELLÉ", "ORG"),
                ("GROUPE HORIZON", "ORG"),
                ("PAUL DURAND", "PER"),
                ("FOURNITURES", "ORG"),
                ("ORION CONSEIL", "ORG"),
                ("MARIE LENOIR", "PER"),
                ("PRESTATIONS", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("COMPANY_NAME", "GROUPE HORIZON") in values
    assert ("PERSON", "PAUL DURAND") in values
    assert ("COMPANY_NAME", "ORION CONSEIL") in values
    assert ("PERSON", "MARIE LENOIR") in values
    assert not any(item.text in {"FOURNITURES", "PRESTATIONS"} for item in results)
    assert all(extracted[item.start:item.end] == item.text for item in results)



def test_xlsx_balance_handles_multiple_sections_with_different_header_layouts(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Grand livre"
    sheet.append(["DATE COMPTABLE", "CODE JRNL", "LIBELLÉ ÉCRITURE", "FOURNISSEUR"])
    sheet.append(["31/01/2026", "ACH", "ACHAT DE MATÉRIEL", "ALPHA SERVICES"])
    sheet.append(["Détail des contacts"])
    sheet.append(["N° COMPTE", "INTITULÉ", "CONTACT", "SOCIÉTÉ"])
    sheet.append(["401000", "FOURNITURES", "CLAIRE MOREAU", "ORION CONSEIL"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("grand_livre_sections.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("31/01/2026", "ORG"),
                ("ACH", "ORG"),
                ("ACHAT DE MATÉRIEL", "ORG"),
                ("ALPHA SERVICES", "ORG"),
                ("401000", "ORG"),
                ("FOURNITURES", "ORG"),
                ("CLAIRE MOREAU", "PER"),
                ("ORION CONSEIL", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("COMPANY_NAME", "ALPHA SERVICES") in values
    assert ("PERSON", "CLAIRE MOREAU") in values
    assert ("COMPANY_NAME", "ORION CONSEIL") in values
    assert not any(
        item.text in {
            "31/01/2026", "ACH", "ACHAT DE MATÉRIEL", "401000", "FOURNITURES",
        }
        for item in results
    )
    assert all(extracted[item.start:item.end] == item.text for item in results)


def test_xlsx_without_headers_preserves_first_data_row_entities(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tiers sans en-tête"
    sheet.append(["T-001", "JEAN DUPONT", "NOVALIS CONSEIL"])
    sheet.append(["T-002", "MARIE LENOIR", "ATELIER ORION"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("tiers_sans_entetes.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("JEAN DUPONT", "PER"),
                ("NOVALIS CONSEIL", "ORG"),
                ("MARIE LENOIR", "PER"),
                ("ATELIER ORION", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("PERSON", "JEAN DUPONT") in values
    assert ("COMPANY_NAME", "NOVALIS CONSEIL") in values
    assert ("PERSON", "MARIE LENOIR") in values
    assert ("COMPANY_NAME", "ATELIER ORION") in values
    assert all(extracted[item.start:item.end] == item.text for item in results)


def test_xlsx_with_merged_section_title_preserves_entities_and_offsets(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Répertoire"
    sheet.merge_cells("A1:C1")
    sheet["A1"] = "RÉPERTOIRE DES TIERS"
    sheet.append(["Identifiant", "Contact", "Société"])
    sheet.append(["T-001", "CLAIRE MOREAU", "DELTA CONSEIL"])
    sheet.append(["T-002", "PAUL DURAND", "ORION SERVICES"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("repertoire_tiers.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("CLAIRE MOREAU", "PER"),
                ("DELTA CONSEIL", "ORG"),
                ("PAUL DURAND", "PER"),
                ("ORION SERVICES", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert "[Feuille : Répertoire]" in extracted
    assert "RÉPERTOIRE DES TIERS" in extracted
    assert ("PERSON", "CLAIRE MOREAU") in values
    assert ("COMPANY_NAME", "DELTA CONSEIL") in values
    assert ("PERSON", "PAUL DURAND") in values
    assert ("COMPANY_NAME", "ORION SERVICES") in values
    assert all(extracted[item.start:item.end] == item.text for item in results)



def test_xlsx_without_headers_in_two_column_layout_keeps_all_identity_rows(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Répertoire simplifié"
    sheet.append(["JEAN DUPONT", "NOVALIS CONSEIL"])
    sheet.append(["MARIE LENOIR", "ATELIER ORION"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("repertoire_sans_entetes.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("JEAN DUPONT", "PER"),
                ("NOVALIS CONSEIL", "ORG"),
                ("MARIE LENOIR", "PER"),
                ("ATELIER ORION", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert ("PERSON", "JEAN DUPONT") in values
    assert ("COMPANY_NAME", "NOVALIS CONSEIL") in values
    assert ("PERSON", "MARIE LENOIR") in values
    assert ("COMPANY_NAME", "ATELIER ORION") in values
    assert all(extracted[item.start:item.end] == item.text for item in results)


def test_xlsx_merged_company_section_title_is_detected_with_exact_offsets(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tiers"
    sheet.merge_cells("A1:C1")
    sheet["A1"] = "SOCIÉTÉ NOVALIS CONSEIL"
    sheet.append(["Identifiant", "Contact", "Organisation"])
    sheet.append(["T-001", "CLAIRE MOREAU", "DELTA CONSEIL"])

    buffer = BytesIO()
    workbook.save(buffer)
    extracted = extract_document_text("tiers_titre_fusionne.xlsx", buffer.getvalue())

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (
                ("Société Novalis Conseil", "ORG"),
                ("Claire Moreau", "PER"),
                ("Delta Conseil", "ORG"),
            ):
                start = value.casefold().find(phrase.casefold())
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=value[start:start + len(phrase)],
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(extracted)
    values = {(item.entity_type, item.text) for item in results}

    assert "SOCIÉTÉ NOVALIS CONSEIL" in extracted
    assert ("COMPANY_NAME", "NOVALIS CONSEIL") in values
    assert ("PERSON", "CLAIRE MOREAU") in values
    assert ("COMPANY_NAME", "DELTA CONSEIL") in values
    assert all(extracted[item.start:item.end] == item.text for item in results)
