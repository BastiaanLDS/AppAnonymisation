from app.services.entity_detection import detect_entities


def test_detects_required_french_company_and_person_identifiers() -> None:
    text = (
        "Jean Dupont travaille chez Novalis Conseil SAS. "
        "SIREN : 732829320 ; SIRET : 73282932000074. "
        "IBAN : FR7630006000011234567890189. "
        "TVA : FR84373282932. "
        "RCS Paris B 732 829 320. "
        "Adresse : 7 rue des Lilas."
    )
    results = detect_entities(text)
    types = {item.entity_type for item in results}
    assert {"PERSON", "COMPANY_NAME", "SIREN", "SIRET", "IBAN", "VAT_NUMBER", "RCS_NUMBER", "POSTAL_ADDRESS"} <= types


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
