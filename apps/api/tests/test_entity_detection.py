import pytest
from app.services.entity_detection import detect_entities


def test_detects_required_french_company_and_person_identifiers() -> None:
    text = (
        "Jean Dupont travaille chez Novalis Conseil SAS. "
        "SIREN : 732829320 ; SIRET : 73282932000074. "
        "IBAN : FR7630006000011234567890189. "
        "TVA : FR44732829320. "
        "RCS Paris B 732 829 320. "
        "EUID : FR.RCS.PARIS.732829320. "
        "Adresse : 7 rue des Lilas."
    )
    results = detect_entities(text)
    types = {item.entity_type for item in results}
    assert {"PERSON", "COMPANY_NAME", "SIREN", "SIRET", "IBAN", "VAT_NUMBER", "EUID", "RCS_NUMBER", "POSTAL_ADDRESS"} <= types


def test_detects_partially_obscured_address() -> None:
    results = detect_entities("Le courrier est envoyé au 7 rue ******.")
    assert any(item.entity_type == "POSTAL_ADDRESS" and "7 rue" in item.text.lower() for item in results)


def test_detects_unlabelled_person_name_in_sentence() -> None:
    results = detect_entities("Le contrat a été signé par Jean Dupont hier.")
    assert any(item.entity_type == "PERSON" and item.text == "Jean Dupont" for item in results)


def test_rejects_invalid_siren_siret_and_iban() -> None:
    results = detect_entities(
        "SIREN 123456789, SIRET 12345678901234, IBAN FR0000000000000000000000000"
    )
    assert not any(item.entity_type in {"SIREN", "SIRET", "IBAN"} for item in results)


def test_respects_confidence_threshold() -> None:
    results = detect_entities("Jean Dupont a signé.", confidence_threshold=0.8)
    assert not any(item.recognizer == "unlabelled_full_name_heuristic" for item in results)



def test_detects_company_name_without_legal_suffix_from_context() -> None:
    results = detect_entities("Le fournisseur est la société Novalis Conseil depuis 2020.")
    assert any(item.entity_type == "COMPANY_NAME" and item.text == "Novalis Conseil" for item in results)


def test_detects_euid_without_losing_identifier_value() -> None:
    results = detect_entities("Identifiant EUID : FR.RCS.PARIS.732829320")
    assert any(item.entity_type == "EUID" and item.text == "FR.RCS.PARIS.732829320" for item in results)


def test_detects_complete_and_obscured_address_variants() -> None:
    text = "Adresse : 7 rue des Lilas, 75000 Paris. Autre adresse : 7 rue ******."
    results = detect_entities(text)
    addresses = [item.text.lower() for item in results if item.entity_type == "POSTAL_ADDRESS"]
    assert any("7 rue des lilas" in value for value in addresses)
    assert any("7 rue" in value and "*" in value for value in addresses)


def test_detects_rcs_without_legal_class_letter() -> None:
    results = detect_entities("Immatriculée au RCS Nanterre 732 829 320.")
    assert any(item.entity_type == "RCS_NUMBER" for item in results)


def test_french_ner_detects_person_and_organization() -> None:
    results = detect_entities(
        "Emmanuel Macron a rencontré des représentants d'Airbus à Toulouse."
    )
    spacy_results = [item for item in results if item.recognizer.startswith("spacy_")]
    assert any(item.entity_type == "PERSON" and item.text == "Emmanuel Macron" for item in spacy_results)
    assert any(item.entity_type == "COMPANY_NAME" and item.text == "Airbus" for item in spacy_results)


def test_french_ner_preserves_exact_character_offsets() -> None:
    text = "Le siège social d'Airbus se trouve à Toulouse."
    results = detect_entities(text)
    for item in results:
        assert text[item.start:item.end] == item.text

 
def test_company_role_context_overrides_spacy_person_misclassification() -> None:
    text = "Sophie Martin, directrice juridique de Novalis Conseil, prépare le contrat."
    results = detect_entities(text)
    novalis = [item for item in results if item.text == "Novalis Conseil"]
    assert len(novalis) == 1
    assert novalis[0].entity_type == "COMPANY_NAME"
    assert novalis[0].recognizer == "company_role_context_regex"

def test_structured_identifiers_are_detected_with_exact_values() -> None:
    text = (
        "SIREN : 732829320 ; SIRET : 73282932000074 ; "
        "IBAN : FR7630006000011234567890189 ; TVA : FR44732829320 ; "
        "EUID : FR.RCS.PARIS.732829320 ; RCS Paris B 732 829 320."
    )
    results = detect_entities(text)
    by_type = {item.entity_type: item.text for item in results}
    assert by_type["SIREN"] == "732829320"
    assert by_type["SIRET"] == "73282932000074"
    assert by_type["IBAN"] == "FR7630006000011234567890189"
    assert by_type["VAT_NUMBER"] == "FR44732829320"
    assert by_type["EUID"] == "FR.RCS.PARIS.732829320"
    assert by_type["RCS_NUMBER"] == "RCS Paris B 732 829 320"


def test_rejects_invalid_french_vat_number() -> None:
    results = detect_entities("Numéro de TVA : FR00732829320.")
    assert not any(item.entity_type == "VAT_NUMBER" for item in results)


def test_detects_address_without_number_and_masked_street_name() -> None:
    text = "Adresse : rue des Lilas, Paris. Adresse secondaire : 7 rue ******, 75001 Paris."
    results = detect_entities(text)
    addresses = [item.text.lower() for item in results if item.entity_type == "POSTAL_ADDRESS"]
    assert any("rue des lilas" in value for value in addresses)
    assert any("rue ******" in value for value in addresses)


def test_all_detections_preserve_exact_character_offsets() -> None:
    text = (
        "SIREN 732829320. SIRET 73282932000074. "
        "IBAN FR7630006000011234567890189. "
        "Adresse : 7 rue ******, 75001 Paris."
    )
    for item in detect_entities(text):
        assert text[item.start:item.end] == item.text




def test_french_ner_ignores_identifier_labels_and_generic_headings(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    text = "SIREN SIRET TVA IBAN EUID RCS Identifiants invalides"
    labels = [
        ("SIREN", "ORG"),
        ("SIRET", "LOC"),
        ("TVA", "ORG"),
        ("IBAN", "LOC"),
        ("EUID", "ORG"),
        ("RCS", "ORG"),
        ("Identifiants invalides", "ORG"),
    ]
    entities = []
    cursor = 0
    for value, label in labels:
        start = text.index(value, cursor)
        entities.append(
            SimpleNamespace(
                text=value,
                label_=label,
                start_char=start,
                end_char=start + len(value),
            )
        )
        cursor = start + len(value)

    class FakeNlp:
        def __call__(self, _text):
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    assert detection._detect_with_french_ner(text) == []


def test_company_context_classifies_lowercase_connectors_as_company(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    text = "Jean Dupont a envoyé un courrier à l'entreprise Bâtiments du Sud."
    start = text.index("Bâtiments du Sud")
    entity = SimpleNamespace(
        text="Bâtiments du Sud",
        label_="LOC",
        start_char=start,
        end_char=start + len("Bâtiments du Sud"),
    )

    class FakeNlp:
        def __call__(self, _text):
            return SimpleNamespace(ents=[entity])

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(text)
    company = [item for item in results if item.text == "Bâtiments du Sud"]
    assert len(company) == 1
    assert company[0].entity_type == "COMPANY_NAME"
    assert company[0].recognizer == "company_context_regex"


def test_french_ner_ignores_generic_heading_personnes(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    text = "# Test de détection — Personnes et entreprises"
    start = text.index("Personnes")
    entity = SimpleNamespace(
        text="Personnes",
        label_="LOC",
        start_char=start,
        end_char=start + len("Personnes"),
    )

    class FakeNlp:
        def __call__(self, _text):
            return SimpleNamespace(ents=[entity])

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    assert detection._detect_with_french_ner(text) == []



@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Jean Dupont", ("PERSON", "Jean Dupont")),
        ("Mme Sophie Martin", ("PERSON", "Sophie Martin")),
        ("Nom : Élodie Martin", ("PERSON", "Élodie Martin")),
        ("Société Novalis Conseil", ("COMPANY_NAME", "Novalis Conseil")),
        ("l'entreprise Bâtiments du Sud", ("COMPANY_NAME", "Bâtiments du Sud")),
        ("Novalis Conseil SAS", ("COMPANY_NAME", "Novalis Conseil SAS")),
        ("SIREN : 732 829 320", ("SIREN", "732 829 320")),
        ("SIRET : 732 829 320 00074", ("SIRET", "732 829 320 00074")),
        ("IBAN : FR76 3000 6000 0112 3456 7890 189", ("IBAN", "FR76 3000 6000 0112 3456 7890 189")),
        ("TVA : FR 44 732829320", ("VAT_NUMBER", "FR 44 732829320")),
        ("EUID : FR.RCS.PARIS.732829320", ("EUID", "FR.RCS.PARIS.732829320")),
        ("RCS Paris B 732 829 320", ("RCS_NUMBER", "RCS Paris B 732 829 320")),
        ("Adresse : 7 rue des Lilas, 75001 Paris", ("POSTAL_ADDRESS", "7 rue des Lilas, 75001 Paris")),
        ("Adresse : 7 rue ******", ("POSTAL_ADDRESS", "7 rue ******")),
    ],
)
def test_required_identifier_variants_are_detected(monkeypatch, text, expected) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    results = detection.detect_entities(text)
    entity_type, value = expected
    assert any(item.entity_type == entity_type and item.text == value for item in results)


@pytest.mark.parametrize(
    "text",
    [
        "SIREN : 123456789",
        "SIRET : 12345678901234",
        "IBAN : FR0000000000000000000000000",
        "TVA : FR00732829320",
        "Un numéro de dossier 202612021234 ne constitue pas un SIREN.",
        "Le montant de la facture est de 732,82 euros.",
        "La réunion aura lieu demain à Paris.",
    ],
)
def test_invalid_or_non_identifying_values_are_not_structured_identifiers(monkeypatch, text) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    results = detection.detect_entities(text)
    structured_types = {"SIREN", "SIRET", "IBAN", "VAT_NUMBER", "EUID", "RCS_NUMBER"}
    assert not any(item.entity_type in structured_types for item in results)


def test_all_detection_offsets_match_exact_source_text(monkeypatch) -> None:
    import app.services.entity_detection as detection

    text = (
        "Mme Sophie Martin représente Novalis Conseil SAS. "
        "SIREN 732 829 320, SIRET 732 829 320 00074, "
        "IBAN FR76 3000 6000 0112 3456 7890 189, "
        "TVA FR 44 732829320, EUID FR.RCS.PARIS.732829320, "
        "RCS Paris B 732 829 320, adresse 7 rue ******."
    )
    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    for item in detection.detect_entities(text):
        assert text[item.start:item.end] == item.text



def test_rejects_reference_number_as_siren_and_digits_inside_invalid_iban(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    text = (
        "Référence interne : DOS-2026-00482. "
        "Faux IBAN : FR00 0000 0000 0000 0000 0000 000."
    )
    results = detection.detect_entities(text)
    assert not any(item.entity_type in {"SIREN", "SIRET", "IBAN"} for item in results)


def test_company_context_handles_quoted_name_and_raison_sociale(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    text = (
        'Le client est la société « Les Jardins du Levant ». '
        "Raison sociale : Atelier des Nuages."
    )
    results = detection.detect_entities(text)
    companies = {
        item.text for item in results if item.entity_type == "COMPANY_NAME"
    }
    assert "Les Jardins du Levant" in companies
    assert "Atelier des Nuages" in companies
    assert not any(
        item.entity_type == "PERSON" and item.text == "Les Jardins"
        for item in results
    )


def test_french_ner_cleans_titles_company_prefixes_and_multiline_spans(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    text = (
        "Mme Élodie Martin. Société Novalis Conseil. "
        "Élodie Martin\nContact administratif."
    )
    spans = [
        ("Mme Élodie Martin", "PER"),
        ("Société Novalis Conseil", "PER"),
        ("Élodie Martin\nContact", "PER"),
    ]
    entities = []
    cursor = 0
    for value, label in spans:
        start = text.index(value.replace("\\n", "\n"), cursor)
        actual = value.replace("\\n", "\n")
        entities.append(
            SimpleNamespace(
                text=actual,
                label_=label,
                start_char=start,
                end_char=start + len(actual),
            )
        )
        cursor = start + len(actual)

    class FakeNlp:
        def __call__(self, _text):
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection._detect_with_french_ner(text)
    assert any(item.entity_type == "PERSON" and item.text == "Élodie Martin" for item in results)
    assert any(item.entity_type == "COMPANY_NAME" and item.text == "Novalis Conseil" for item in results)
    assert all(text[item.start:item.end] == item.text for item in results)
    assert not any(item.text.endswith("Contact") for item in results)


def test_french_ner_does_not_emit_locations_as_direct_identifiers(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    text = "La réunion aura lieu à Lyon."
    start = text.index("Lyon")
    entity = SimpleNamespace(
        text="Lyon",
        label_="LOC",
        start_char=start,
        end_char=start + len("Lyon"),
    )

    class FakeNlp:
        def __call__(self, _text):
            return SimpleNamespace(ents=[entity])

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    assert detection._detect_with_french_ner(text) == []



def test_fec_detection_ignores_headers_and_accounting_labels_but_keeps_contextual_names(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    header = (
        "JournalCode\tJournalLib\tEcritureNum\tEcritureDate\tCompteNum\tCompteLib\t"
        "CompAuxNum\tCompAuxLib\tPieceRef\tPieceDate\tEcritureLib\tDebit\tCredit\t"
        "EcritureLet\tDateLet\tValidDate\tMontantdevise\tIdevise"
    )
    rows = [
        "BQ\tBanque\t1\t20261201\t512000\tBanque\t\tBNP Paribas Compte Pro FR76XXXX1234\t"
        "BQ20260001\t20261201\tApport capital Bastien Martin\t100\t0\t\t\t20261201\t\t",
        "OD\tOpérations diverses\t2\t20261201\t101000\tCapital\t\tEURL Martin Conseil\t"
        "OD20260002\t20261201\tCapital EURL Martin Conseil\t0\t100\t\t\t20261201\t\t",
        "OD\tOpérations diverses\t3\t20261201\t622000\tHonoraires\t\tCabinet Durand & Associés\t"
        "OD20260003\t20261201\tHonoraires Operations Diverses\t100\t0\t\t\t20261201\t\t",
        "OD\tOpérations diverses\t4\t20261201\t622000\tPrestations\t\tCHU Dijon Bourgogne\t"
        "OD20260004\t20261201\tFacture client Groupe Santé Bourgogne\t100\t0\t\t\t20261201\t\t",
        "OD\tOpérations diverses\t5\t20261201\t455000\tAssocié\t\tBastiaan Martin\t"
        "OD20260004\t20261201\tCompte courant associé Bastiaan Martin\t0\t100\t\t\t20261201\t\t",
    ]
    text = header + "\n" + "\n".join(rows) + "\n"

    results = detection.detect_entities(text)
    values = {(item.entity_type, item.text) for item in results}

    assert ("PERSON", "Bastien Martin") in values
    assert ("PERSON", "Bastiaan Martin") in values
    assert ("COMPANY_NAME", "EURL Martin Conseil") in values
    assert ("COMPANY_NAME", "CHU Dijon Bourgogne") in values
    assert ("COMPANY_NAME", "Groupe Santé Bourgogne") in values
    assert ("IBAN", "FR76XXXX1234") in values
    assert not any(
        item.text in {
            "JournalLib", "EcritureNum", "EcritureDate", "CompteLib",
            "CompAuxLib", "PieceDate", "EcritureLib", "Operations Diverses",
            "Honoraires", "BQ", "Banque",
        }
        for item in results
    )
    assert all(text[item.start:item.end] == item.text for item in results)



def test_detects_explicitly_masked_partial_iban(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    results = detection.detect_entities("Compte bancaire : FR76XXXX1234")
    matches = [item for item in results if item.entity_type == "IBAN"]
    assert len(matches) == 1
    assert matches[0].text == "FR76XXXX1234"
    assert matches[0].recognizer == "iban_masked_regex"



def test_fec_context_detection_rejects_single_word_people_and_detects_company_suffix(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    header = (
        "JournalCode\tJournalLib\tEcritureNum\tEcritureDate\tCompteNum\tCompteLib\t"
        "CompAuxNum\tCompAuxLib\tPieceRef\tPieceDate\tEcritureLib\tDebit\tCredit"
    )
    rows = [
        "OD\tOpérations diverses\t1\t20261201\t622000\tPrestations\t\t\t"
        "OD1\t20261201\tFacture client Groupe Santé Bourgogne\t100\t0",
        "OD\tOpérations diverses\t2\t20261201\t622000\tPrestations\t\t\t"
        "OD2\t20261201\tFacture client YouTrust SAS\t100\t0",
        "OD\tOpérations diverses\t3\t20261201\t622000\tPrestations\t\t\t"
        "OD3\t20261201\tRémunération mensuelle\t100\t0",
    ]
    text = header + "\n" + "\n".join(rows) + "\n"
    results = detection.detect_entities(text)
    values = {(item.entity_type, item.text) for item in results}

    assert ("COMPANY_NAME", "Groupe Santé Bourgogne") in values
    assert ("COMPANY_NAME", "YouTrust SAS") in values
    assert not any(item.entity_type == "PERSON" for item in results)
    assert all(text[item.start:item.end] == item.text for item in results)

def test_fec_detects_company_names_from_compte_lib_and_compauxlib(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    header = (
        "JournalCode\tJournalLib\tEcritureNum\tEcritureDate\tCompteNum\tCompteLib\t"
        "CompAuxNum\tCompAuxLib\tPieceRef\tPieceDate\tEcritureLib\tDebit\tCredit"
    )
    rows = [
        "VT\tVentes\t1\t20260115\t411000\tClient Groupe Santé Bourgogne\tCLI001\tCHU Dijon Bourgogne\tFAC1\t20260115\tMission audit sécurité SI\t100\t0",
        "VT\tVentes\t2\t20260120\t411000\tClient YouTrust SAS\tCLI002\tYouTrust SAS\tFAC2\t20260120\tDéveloppement module signature électronique\t100\t0",
        "OD\tOpérations diverses\t3\t20260131\t646000\tCotisations TNS URSSAF Bourgogne\tURS01\t\tURS1\t20260131\tCotisations sociales gérant\t100\t0",
    ]
    text = header + "\n" + "\n".join(rows) + "\n"
    results = detection.detect_entities(text)
    values = {(item.entity_type, item.text) for item in results}

    assert ("COMPANY_NAME", "Groupe Santé Bourgogne") in values
    assert ("COMPANY_NAME", "YouTrust SAS") in values
    assert ("COMPANY_NAME", "URSSAF Bourgogne") in values
    assert ("COMPANY_NAME", "CHU Dijon Bourgogne") in values
    assert all(text[item.start:item.end] == item.text for item in results)



def test_fec_detects_single_word_names_in_explicit_accounting_contexts(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    header = (
        "JournalCode\tJournalLib\tEcritureNum\tEcritureDate\tCompteNum\tCompteLib\t"
        "CompAuxNum\tCompAuxLib\tPieceRef\tPieceDate\tEcritureLib\tDebit\tCredit"
    )
    rows = [
        "VT\tVentes\t1\t20260115\t445710\tTVA collectée\t\t\tFAC1\t20260115\tTVA facture YouTrust\t0\t100",
        "OD\tOpérations diverses\t2\t20260131\t641100\tRémunération gérant Bastiaan\t\t\tPAIE1\t20260131\tRémunération mensuelle\t100\t0",
        "OD\tOpérations diverses\t3\t20260131\t646000\tCotisations sociales\t\t\tURS1\t20260131\tCotisations sociales gérant\t100\t0",
    ]
    text = header + "\n" + "\n".join(rows) + "\n"
    results = detection.detect_entities(text)
    values = {(item.entity_type, item.text) for item in results}

    assert ("COMPANY_NAME", "YouTrust") in values
    assert ("PERSON", "Bastiaan") in values
    assert not any(
        item.entity_type == "PERSON" and item.text in {"sociales", "mensuelle"}
        for item in results
    )
    assert all(text[item.start:item.end] == item.text for item in results)



def test_structural_table_headers_are_excluded_without_accounting_word_list(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    text = (
        "[Feuille : Balance]\n"
        "Compte\tLibellé\tSOLDE\tCRÉDIT\tREPORT A\tDate opération\n"
        "401000\tFOURNITURES DE BUREAU\t100\t0\t0\t2026-01-31\n"
    )

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for label in ("SOLDE", "CRÉDIT", "REPORT A", "Libellé"):
                start = value.casefold().index(label.casefold())
                entities.append(SimpleNamespace(
                    text=value[start:start + len(label)],
                    label_="ORG",
                    start_char=start,
                    end_char=start + len(label),
                ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    assert detection.detect_entities(text) == []


def test_table_header_detection_uses_layout_not_known_accounting_terms() -> None:
    import app.services.entity_detection as detection

    text = (
        "Code\tIntitulé opération\tValeur antérieure\tMouvement période\tValeur finale\n"
        "401000\tFOURNITURES DE BUREAU\t100\t25\t125\n"
    )
    ranges = detection._tabular_header_ranges(text)
    header = text.splitlines()[0]
    assert len(ranges) == 1
    assert text[ranges[0][0]:ranges[0][1]] == header


def test_fec_contextual_names_are_detected_when_values_are_uppercase(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    header = (
        "JournalCode\tJournalLib\tEcritureNum\tEcritureDate\tCompteNum\tCompteLib\t"
        "CompAuxNum\tCompAuxLib\tPieceRef\tPieceDate\tEcritureLib\tDebit\tCredit"
    )
    rows = [
        "OD\tOPERATIONS DIVERSES\t1\t20261201\t641100\tREMUNERATION GERANT BASTIAAN\t\t\t"
        "PAIE1\t20261201\tFACTURE CLIENT YOUTRUST SAS\t100\t0",
        "VT\tVENTES\t2\t20261202\t411000\tCLIENT GROUPE SANTE BOURGOGNE\tCLI1\t"
        "CHU DIJON BOURGOGNE\tFAC2\t20261202\tMISSION AUDIT\t200\t0",
        "OD\tOPERATIONS DIVERSES\t3\t20261203\t641100\tREMUNERATION MENSUELLE\t\t\t"
        "PAIE3\t20261203\tCOTISATIONS SOCIALES\t100\t0",
    ]
    text = header + "\n" + "\n".join(rows) + "\n"

    results = detection.detect_entities(text)
    values = {(item.entity_type, item.text) for item in results}

    assert ("PERSON", "BASTIAAN") in values
    assert ("COMPANY_NAME", "YOUTRUST SAS") in values
    assert not any(item.entity_type == "COMPANY_NAME" and item.text == "FACTURE CLIENT YOUTRUST SAS" for item in results)
    assert ("COMPANY_NAME", "GROUPE SANTE BOURGOGNE") in values
    assert ("COMPANY_NAME", "CHU DIJON BOURGOGNE") in values
    assert not any(
        item.entity_type == "PERSON" and item.text in {"MENSUELLE", "SOCIALES"}
        for item in results
    )
    assert all(text[item.start:item.end] == item.text for item in results)


def test_uppercase_token_normalization_preserves_original_offsets() -> None:
    import app.services.entity_detection as detection

    original = "FACTURE CLIENT YOUTRUST SAS"
    normalized, offsets = detection._titlecase_uppercase_tokens(original)
    assert normalized == "Facture Client Youtrust Sas"
    start = normalized.index("Youtrust")
    end = start + len("Youtrust")
    original_start = offsets[start]
    original_end = offsets[end - 1] + 1
    assert original[original_start:original_end] == "YOUTRUST"



def test_generic_ner_recognizes_uppercase_person_and_company_with_original_offsets(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.services.entity_detection as detection

    text = "CONTACT : JEAN DUPONT FOURNISSEUR YOUTRUST SAS"

    class FakeNlp:
        def __call__(self, value):
            entities = []
            for phrase, label in (("Jean Dupont", "PER"), ("Youtrust Sas", "ORG")):
                start = value.find(phrase)
                if start >= 0:
                    entities.append(SimpleNamespace(
                        text=phrase,
                        label_=label,
                        start_char=start,
                        end_char=start + len(phrase),
                    ))
            return SimpleNamespace(ents=entities)

    monkeypatch.setattr(detection, "_load_french_ner", lambda: FakeNlp())
    results = detection.detect_entities(text)
    values = {(item.entity_type, item.text) for item in results}

    assert ("PERSON", "JEAN DUPONT") in values
    assert ("COMPANY_NAME", "YOUTRUST SAS") in values
    assert all(text[item.start:item.end] == item.text for item in results)


def test_balance_keeps_intitule_column_eligible_and_ignores_financial_columns(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    text = (
        "[Feuille : Balance]\n"
        "N° Compte\tIntitulé\tMvt débit\tMvt crédit\tSolde débit\t"
        "Solde crédit\tDébit N-1\tCrédit N-1\n"
        "401000\tALPHA CONSEIL SAS\t100\t0\t100\t0\t80\t0\n"
        "411000\tClient YouTrust SAS\t0\t250\t0\t250\t0\t200\n"
        "401100\tFOURNITURES DE BUREAU\t50\t0\t50\t0\t40\t0\n"
    )

    excluded = detection._tabular_non_entity_cell_ranges(text)
    header = text.splitlines()[1]
    header_start = text.index(header)
    row_start = text.index("401000")
    cells = text.splitlines()[2].split("\t")
    intitule_start = row_start + len(cells[0]) + 1
    assert not detection._overlaps_ranges(intitule_start, intitule_start + len(cells[1]), excluded)
    assert detection._overlaps_ranges(intitule_start + len(cells[1]) + 1, row_start + len(text.splitlines()[2]), excluded)

    results = detection.detect_entities(text)
    values = {(item.entity_type, item.text) for item in results}
    assert ("COMPANY_NAME", "ALPHA CONSEIL SAS") in values
    assert ("COMPANY_NAME", "YouTrust SAS") in values
    assert not any(item.text == "FOURNITURES DE BUREAU" for item in results)
    assert all(text[item.start:item.end] == item.text for item in results)


def test_fec_is_recognized_when_embedded_in_xlsx_sheet_extraction() -> None:
    import app.services.entity_detection as detection

    text = (
        "[Feuille : Export FEC]\n"
        "JournalCode\tJournalLib\tEcritureNum\tEcritureDate\tCompteNum\t"
        "CompteLib\tCompAuxNum\tCompAuxLib\tPieceRef\tPieceDate\t"
        "EcritureLib\tDebit\tCredit\n"
        "VT\tVentes\t1\t20260115\t411000\tClient\tCLI001\t"
        "ALPHA CONSEIL SAS\tFAC1\t20260115\tFacture client ALPHA CONSEIL SAS\t100\t0"
    )
    assert detection._is_fec_text(text)


@pytest.mark.parametrize("separator", ["\t", ";", "|"])
def test_fec_format_recognition_accepts_common_delimiters_and_sheet_metadata(separator) -> None:
    import app.services.entity_detection as detection

    header = separator.join([
        "JournalCode", "JournalLib", "EcritureNum", "EcritureDate",
        "CompteNum", "CompteLib", "CompAuxNum", "CompAuxLib",
        "PieceRef", "PieceDate", "EcritureLib", "Debit", "Credit",
        "EcritureLet", "DateLet", "ValidDate", "Montantdevise", "Idevise",
    ])
    text = "[Feuille : Export comptable]\n\ufeff" + header + "\n"
    assert detection._is_fec_text(text)


def test_fec_format_recognition_does_not_match_a_later_narrative_line() -> None:
    import app.services.entity_detection as detection

    text = (
        "Export comptable du 04/12/2026\n"
        "JournalCode;JournalLib;EcritureNum;EcritureDate;CompteNum;"
        "CompteLib;CompAuxNum;CompAuxLib;PieceRef;PieceDate;EcritureLib;"
        "Debit;Credit"
    )
    assert not detection._is_fec_text(text)

def test_balance_alternative_headers_exclude_financial_columns_only(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    headers = [
        "N° de compte",
        "Intitulé",
        "Mouv. débit",
        "Mouv. crédit",
        "Solde débiteur",
        "Solde créditeur",
        "Débit exercice précédent",
        "Crédit exercice précédent",
    ]
    values = [
        "401000",
        "ALPHA CONSEIL SAS",
        "100",
        "0",
        "100",
        "0",
        "80",
        "0",
    ]
    text = "\t".join(headers) + "\n" + "\t".join(values) + "\n"
    excluded = detection._tabular_non_entity_cell_ranges(text)

    offsets = []
    cursor = len("\t".join(headers)) + 1
    for value in values:
        offsets.append((cursor, cursor + len(value)))
        cursor += len(value) + 1

    # Account numbers are structural identifiers; descriptive labels remain eligible.
    assert detection._overlaps_ranges(offsets[0][0], offsets[0][1], excluded)
    assert not detection._overlaps_ranges(offsets[1][0], offsets[1][1], excluded)

    # Movement, balance and prior-period amounts are structural financial data.
    for start, end in offsets[2:]:
        assert detection._overlaps_ranges(start, end, excluded)

    # Validate the end-to-end detector, not only the column-range helper.
    results = detection.detect_entities(text)
    assert ("COMPANY_NAME", "ALPHA CONSEIL SAS") in {
        (item.entity_type, item.text) for item in results
    }
    assert all(text[item.start:item.end] == item.text for item in results)




def test_fec_detects_person_names_in_entry_descriptions_and_reuses_all_occurrences(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    header = (
        "JournalCode\tJournalLib\tEcritureNum\tEcritureDate\tCompteNum\tCompteLib\t"
        "CompAuxNum\tCompAuxLib\tPieceRef\tPieceDate\tEcritureLib\tDebit\tCredit"
    )
    rows = [
        "VE\tVentes\t1\t20260105\t411000\tClients\tCLI001\tALPHA CONSEIL SAS\tFAC1\t20260105\tFacture client ALPHA CONSEIL SAS - contact Sophie Martin\t100\t0",
        "VE\tVentes\t2\t20260105\t706000\tPrestations\t\t\tFAC1\t20260105\tPrestation de conseil - dossier Sophie Martin\t0\t100",
        "AC\tAchats\t3\t20260108\t401000\tFournisseurs\tFOU014\tSOCIETE_002\tF-8841\t20260108\tFacture SOCIETE_002 - interlocuteur Karim Benali\t0\t100",
        "OD\tOD\t4\t20260131\t641100\tSalaires\t\t\tPAY1\t20260131\tPaie janvier - Claire Dubois - matricule EMP-0042\t100\t0",
        "VE\tVentes\t5\t20260202\t706000\tPrestations\t\t\tFAC2\t20260202\tMission audit interne - Marc Petit\t0\t100",
        "AC\tAchats\t6\t20260204\t622600\tHonoraires\t\t\tF-9920\t20260204\tHonoraires SOCIETE_004 - Me Elise Durand\t100\t0",
        "OD\tOD\t7\t20260228\t641100\tSalaires\t\t\tPAY2\t20260228\tVirement salaire Julien Moreau\t100\t0",
        "VE\tVentes\t8\t20260303\t706000\tPrestations\t\t\tFAC3\t20260303\tFacture client SOCIETE_005 - contact Nadia Laurent\t0\t100",
        "BQ\tBanque\t9\t20260305\t512000\tBanque\t\t\tVIR1\t20260305\tVirement reçu de ALPHA CONSEIL SAS\t100\t0",
        "BQ\tBanque\t10\t20260306\t512000\tBanque\t\t\tVIR2\t20260306\tVirement reçu de DELTA INDUSTRIE SAS\t100\t0",
    ]
    text = header + "\n" + "\n".join(rows) + "\n"
    results = detection.detect_entities(text)
    found = {(item.entity_type, item.text) for item in results}

    for name in (
        "Sophie Martin", "Karim Benali", "Claire Dubois", "Marc Petit",
        "Elise Durand", "Julien Moreau", "Nadia Laurent",
    ):
        assert ("PERSON", name) in found
    assert ("COMPANY_NAME", "ALPHA CONSEIL SAS") in found
    assert sum(1 for item in results if item.entity_type == "COMPANY_NAME" and item.text == "ALPHA CONSEIL SAS") == 3
    assert ("COMPANY_NAME", "DELTA INDUSTRIE SAS") in found
    assert ("EMPLOYEE_ID", "EMP-0042") in found
    assert all(text[item.start:item.end] == item.text for item in results)


def test_fec_employee_id_pattern_captures_identifier_without_label(monkeypatch) -> None:
    import app.services.entity_detection as detection

    monkeypatch.setattr(detection, "_load_french_ner", lambda: None)
    text = "Matricule EMP-0042"
    results = detection.detect_entities(text)
    matches = [item for item in results if item.entity_type == "EMPLOYEE_ID"]
    assert len(matches) == 1
    assert matches[0].text == "EMP-0042"
