import re
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Detection:
    entity_type: str
    start: int
    end: int
    text: str
    confidence: float
    recognizer: str


# Patterns are deliberately conservative. Structured identifiers are validated
# before being emitted; context-bearing patterns reduce accidental number matches.
PATTERNS = (
    ("EMAIL_ADDRESS", re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"), 0.99, "email_regex"),
    ("IBAN", re.compile(r"(?i)\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]){11,30}\b"), 0.99, "iban_regex"),
    ("SIRET", re.compile(r"(?<!\d)(?:\d[ .-]?){13}\d(?!\d)"), 0.99, "siret_regex"),
    ("SIREN", re.compile(r"(?<!\d)(?:\d[ .-]?){8}\d(?!\d)"), 0.98, "siren_regex"),
    ("VAT_NUMBER", re.compile(r"(?i)\b(?:FR[ ]?[0-9A-Z]{2}[ ]?(?:[0-9 ]{9})|(?:DE\d{9}|IT\d{11}|ES[A-Z0-9]\d{7}[A-Z0-9]|NL[A-Z0-9]{12}|BE0?\d{9}|LU\d{8}|IE[A-Z0-9]{8,9}|PT\d{9}|PL\d{10}|ATU\d{8}|DK\d{8}|SE\d{12}|FI\d{8}|EL\d{9}|CZ\d{8,10}|RO\d{2,10}))\b"), 0.98, "vat_number_regex"),
    ("EUID", re.compile(r"(?i)\bEUID\s*[:#-]?\s*([A-Z]{2}[A-Z0-9.-]{4,})"), 0.99, "euid_context_regex"),
    ("RCS_NUMBER", re.compile(r"(?i)\bRCS\s+[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ .'-]{1,35}?\s+(?:[AB]\s*)?\d{3}[ .]?\d{3}[ .]?\d{3}\b"), 0.99, "rcs_context_regex"),
    ("POSTAL_ADDRESS", re.compile(r"(?i)\b(?:(?:\d{1,5}\s*(?:bis|ter|quater)?\s+)?(?:rue|avenue|av\.?|boulevard|bd\.?|place|impasse|chemin|route|allée|allee|passage|quai|cours|square|résidence|residence|voie|lieu-dit)\s+[A-ZÀ-ÖØ-Þ0-9*#][A-ZÀ-ÖØ-Þa-zà-öø-ÿ0-9'’ .,*#-]{0,65})"), 0.90, "french_address_regex"),
    ("COMPANY_NAME", re.compile(r"\b[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:[ ]+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*){0,5}[ ]+(?i:SASU?|SARL|EURL|SA|SNC|SCI|SCOP|SELARL|SELAS|ASSOCIATION|ASSO)\b"), 0.93, "company_legal_form_regex"),
    ("COMPANY_NAME", re.compile(r"(?i:\b(?:société|societe|entreprise|groupe|établissement|etablissement|fournisseur|client))\s+(?:(?i:dénommée?|nommée?)\s+)?([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:[ ]+(?:(?i:(?:de|du|des|la|le|les|et|au|aux)\b|d')|[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*)){0,5})"), 0.86, "company_context_regex"),
    ("COMPANY_NAME", re.compile(r"(?i)\b(?:(?:directeur(?:\s+(?:général|juridique|commercial|financier|des\s+ressources\s+humaines))?|directrice(?:\s+(?:générale|juridique|commerciale|financière|des\s+ressources\s+humaines))?)|président(?:e)?|gérant(?:e)?|fondateur|fondatrice|responsable)\s+de\s+(?:la\s+)?([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:[ ]+(?:(?i:(?:de|du|des|la|le|les|et|au|aux)\b|d')|[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*)){0,5})"), 0.91, "company_role_context_regex"),
    ("PERSON", re.compile(r"(?im)^\s*nom\s*:\s*([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:[ -][A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){1,3})\s*$"), 0.92, "labelled_name_fr_regex"),
    ("PERSON", re.compile(r"(?i)\b(?:M(?:onsieur)?|Mme?|Madame)\.?\s+([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:[ -][A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){0,2})"), 0.90, "courtesy_title_name_regex"),
    ("PERSON", re.compile(r"\b[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30}[ ]+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30}\b"), 0.72, "unlabelled_full_name_heuristic"),
    ("PHONE_NUMBER", re.compile(r"(?<!\w)(?:\+33[ .-]?|0)[1-9](?:[ .-]?\d{2}){4}(?!\w)"), 0.95, "phone_fr_regex"),
)


@lru_cache(maxsize=1)
def _load_french_ner():
    """Load the local French spaCy NER pipeline once per API process."""
    try:
        import spacy

        return spacy.load(
            "fr_core_news_sm",
            disable=["tagger", "parser", "morphologizer", "attribute_ruler", "lemmatizer"],
        )
    except (ImportError, OSError):
        # Keep deterministic detection available in lightweight/test environments.
        return None


def _detect_with_french_ner(text: str) -> list[Detection]:
    nlp = _load_french_ner()
    if nlp is None:
        return []

    # fr_core_news_sm uses PER/ORG/LOC labels (not PERSON/GPE).
    label_mapping = {
        "PER": ("PERSON", 0.82),
        "PERSON": ("PERSON", 0.82),
        "ORG": ("COMPANY_NAME", 0.80),
        "LOC": ("LOCATION", 0.74),
        "GPE": ("LOCATION", 0.74),
        "FAC": ("LOCATION", 0.74),
    }
    doc = nlp(text)
    detections = []
    non_entity_labels = {
        "siren", "siret", "tva", "iban", "euid", "rcs",
        "nom", "prenom", "prénom", "adresse", "personnes", "entreprises", "identifiants invalides",
    }
    for entity in doc.ents:
        # spaCy sometimes labels form headings and identifier-field labels as
        # organizations or locations. They are metadata, not identifying values.
        normalized_text = " ".join(entity.text.casefold().split()).strip(" :;,.")
        mapped = label_mapping.get(entity.label_)
        if (
            mapped is None
            or not normalized_text
            or normalized_text in non_entity_labels
        ):
            continue
        entity_type, confidence = mapped
        detections.append(
            Detection(
                entity_type=entity_type,
                start=entity.start_char,
                end=entity.end_char,
                text=entity.text,
                confidence=confidence,
                recognizer=f"spacy_fr_core_news_sm_{entity.label_.lower()}",
            )
        )
    return detections


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _luhn_valid(value: str) -> bool:
    digits = _digits(value)
    if not digits:
        return False
    total = 0
    parity = len(digits) % 2
    for index, char in enumerate(digits):
        number = int(char)
        if index % 2 == parity:
            number *= 2
            if number > 9:
                number -= 9
        total += number
    return total % 10 == 0


def _iban_valid(value: str) -> bool:
    compact = re.sub(r"\s+", "", value).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", compact):
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(str(ord(char) - 55) if char.isalpha() else char for char in rearranged)
    remainder = 0
    for offset in range(0, len(numeric), 7):
        remainder = int(str(remainder) + numeric[offset:offset + 7]) % 97
    return remainder == 1


def _valid_french_vat(value: str) -> bool:
    compact = re.sub(r"\s+", "", value).upper()
    match = re.fullmatch(r"FR([0-9A-Z]{2})(\d{9})", compact)
    if not match:
        return False
    key, siren = match.groups()
    if not key.isdigit():
        return True  # Some French VAT identifiers use an alphanumeric key.
    return int(key) == (12 + 3 * (int(siren) % 97)) % 97


def _valid_candidate(entity_type: str, value: str) -> bool:
    if entity_type == "IBAN":
        return _iban_valid(value)
    if entity_type == "SIREN":
        return len(_digits(value)) == 9 and _luhn_valid(value)
    if entity_type == "SIRET":
        digits = _digits(value)
        return len(digits) == 14 and _luhn_valid(digits)
    if entity_type == "VAT_NUMBER" and value.upper().replace(" ", "").startswith("FR"):
        return _valid_french_vat(value)
    return True


def detect_entities(text: str, confidence_threshold: float = 0.7) -> list[Detection]:
    found: list[Detection] = []
    for entity_type, pattern, confidence, recognizer in PATTERNS:
        for match in pattern.finditer(text):
            # Capture only the identifier/name when a contextual prefix is used.
            if match.lastindex and (entity_type in {"PERSON", "EUID"} or recognizer in {"company_context_regex", "company_role_context_regex"}):
                start, end = match.span(1)
            else:
                start, end = match.span()
            candidate = text[start:end].strip().rstrip(".,;:")
            if (
                recognizer == "unlabelled_full_name_heuristic"
                and candidate.split()
                and candidate.split()[0].casefold().rstrip(".")
                in {
                    "m", "mme", "mr", "mrs", "monsieur", "madame",
                    "société", "societe", "entreprise", "groupe",
                    "établissement", "etablissement", "fournisseur", "client",
                }
            ):
                # Do not let the generic two-capitalized-words heuristic
                # consume titles or company-context prefixes before the
                # more specific recognizers can capture the actual value.
                continue
            if confidence < confidence_threshold or not _valid_candidate(entity_type, candidate):
                continue
            # Keep offsets aligned with the exact returned surface text.
            leading = len(text[start:end]) - len(text[start:end].lstrip())
            start += leading
            end = start + len(candidate)
            found.append(Detection(
                entity_type=entity_type,
                start=start,
                end=end,
                text=candidate,
                confidence=confidence,
                recognizer=recognizer,
            ))

    # Add local French NER candidates; structured identifiers remain rule-based.
    found.extend(
        item for item in _detect_with_french_ner(text)
        if item.confidence >= confidence_threshold
    )

    # Prefer the most specific/longest detection when patterns overlap.
    found.sort(key=lambda item: (item.start, -(item.end - item.start), -item.confidence))
    accepted: list[Detection] = []
    for item in found:
        if any(item.start < prior.end and prior.start < item.end for prior in accepted):
            continue
        accepted.append(item)
    return sorted(accepted, key=lambda item: item.start)
