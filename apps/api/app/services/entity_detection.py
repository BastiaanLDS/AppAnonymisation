import re
import unicodedata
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
    ("IBAN", re.compile(r"(?i)\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9*]){4,30}\b"), 0.90, "iban_masked_regex"),
    ("SIRET", re.compile(r"(?<![A-Z0-9])(?:\d[ .]?){13}\d(?![A-Z0-9])"), 0.99, "siret_regex"),
    ("SIREN", re.compile(r"(?<![A-Z0-9])(?:\d[ .]?){8}\d(?![A-Z0-9])"), 0.98, "siren_regex"),
    ("VAT_NUMBER", re.compile(r"(?i)\b(?:FR[ ]?[0-9A-Z]{2}[ ]?(?:[0-9 ]{9})|(?:DE\d{9}|IT\d{11}|ES[A-Z0-9]\d{7}[A-Z0-9]|NL[A-Z0-9]{12}|BE0?\d{9}|LU\d{8}|IE[A-Z0-9]{8,9}|PT\d{9}|PL\d{10}|ATU\d{8}|DK\d{8}|SE\d{12}|FI\d{8}|EL\d{9}|CZ\d{8,10}|RO\d{2,10}))\b"), 0.98, "vat_number_regex"),
    ("EUID", re.compile(r"(?i)\bEUID\s*[:#-]?\s*([A-Z]{2}[A-Z0-9.-]{4,})"), 0.99, "euid_context_regex"),
    ("RCS_NUMBER", re.compile(r"(?i)\bRCS\s+(?:de\s+)?[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]*(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]*)?\s+(?:[AB]\s*)?\d{3}[ .]?\d{3}[ .]?\d{3}\b"), 0.99, "rcs_context_regex"),
    ("POSTAL_ADDRESS", re.compile(r"(?i)\b(?:(?:\d{1,5}\s*(?:bis|ter|quater)?\s+)?(?:rue|avenue|av\.?|boulevard|bd\.?|place|impasse|chemin|route|allée|allee|passage|quai|cours|square|résidence|residence|voie|lieu-dit)\s+[A-ZÀ-ÖØ-Þ0-9*#][A-ZÀ-ÖØ-Þa-zà-öø-ÿ0-9'’ .,*#-]{0,65})"), 0.90, "french_address_regex"),
    ("COMPANY_NAME", re.compile(r"\b[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:[ ]+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*){0,5}[ ]+(?i:SASU?|SARL|EURL|SA|SNC|SCI|SCOP|SELARL|SELAS|ASSOCIATION|ASSO)\b"), 0.93, "company_legal_form_regex"),
    ("COMPANY_NAME", re.compile(r"(?i:\b(?:raison\s+sociale|société|societe|entreprise|groupe|établissement|etablissement|fournisseur|client))\s*[:：]?\s*(?:(?i:dénommée?|nommée?)\s+)?[«“\"]?\s*([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:[ ]+(?:(?i:(?:de|du|des|la|le|les|et|au|aux)\b|d')|[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*)){0,5})"), 0.86, "company_context_regex"),
    ("COMPANY_NAME", re.compile(r"(?i)\b(?:(?:directeur(?:\s+(?:général|juridique|commercial|financier|des\s+ressources\s+humaines))?|directrice(?:\s+(?:générale|juridique|commerciale|financière|des\s+ressources\s+humaines))?)|président(?:e)?|gérant(?:e)?|fondateur|fondatrice|responsable)\s+de\s+(?:la\s+)?([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:[ ]+(?:(?i:(?:de|du|des|la|le|les|et|au|aux)\b|d')|[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*)){0,5})"), 0.91, "company_role_context_regex"),
    ("PERSON", re.compile(r"(?im)^\s*nom\s*:\s*([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:[ -][A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){1,3})\s*$"), 0.92, "labelled_name_fr_regex"),
    ("PERSON", re.compile(r"(?i)\b(?:M(?:onsieur)?|Mme?|Madame)\.?\s+([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:[ -][A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){0,2})"), 0.90, "courtesy_title_name_regex"),
    ("PERSON", re.compile(r"\b[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30}[ ]+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30}\b"), 0.72, "unlabelled_full_name_heuristic"),
    ("PHONE_NUMBER", re.compile(r"(?<!\w)(?:\+33[ .-]?|0)[1-9](?:[ .-]?\d{2}){4}(?!\w)"), 0.95, "phone_fr_regex"),
    ("EMPLOYEE_ID", re.compile(r"(?i)\bmatricule\s*[:#-]?\s*([A-Z][A-Z0-9/_-]{2,})\b"), 0.99, "employee_id_context_regex"),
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


def _tabular_header_ranges(text: str) -> list[tuple[int, int]]:
    """Locate table headers from tabular layout, without an accounting-word blacklist."""
    lines = text.splitlines(keepends=True)
    ranges: list[tuple[int, int]] = []
    offset = 0
    previous_nonempty: str | None = None
    for index, line in enumerate(lines):
        raw = line.rstrip("\r\n")
        stripped = raw.strip()
        if stripped.startswith("[Feuille :") and stripped.endswith("]"):
            ranges.append((offset, offset + len(raw)))
            previous_nonempty = raw
            offset += len(line)
            continue
        if not stripped:
            offset += len(line)
            continue
        cells = raw.split("\t")
        nonempty = [cell.strip() for cell in cells if cell.strip()]
        next_raw = lines[index + 1].rstrip("\r\n") if index + 1 < len(lines) else ""
        next_cells = next_raw.split("\t")
        enough_cells = len(cells) >= 3 and len(nonempty) >= 3
        mostly_filled = bool(cells) and len(nonempty) / len(cells) >= 0.60
        distinct_labels = bool(nonempty) and len({cell.casefold() for cell in nonempty}) / len(nonempty) >= 0.80
        mostly_text = bool(nonempty) and sum(
            bool(re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ]", cell)) for cell in nonempty
        ) / len(nonempty) >= 0.70
        # A first data row can look exactly like a header (especially in
        # uppercase exports). Require at least one recognizable column label
        # before excluding the row from entity detection.
        header_terms = re.compile(
            r"(?i)\b(?:nom|pr[ée]nom|contact|soci[ée]t[ée]|organisation|"
            r"entreprise|fournisseur|client|identifiant|code|libell[ée]|"
            r"date|journal|num[ée]ro|compte|solde|d[ée]bit|cr[ée]dit|"
            r"montant|r[ée]f[ée]rence|adresse|t[ée]l[ée]phone|email|"
            r"courriel|raison sociale)\b"
        )
        has_header_label = any(header_terms.search(cell) for cell in nonempty)
        next_row_matches = len(next_cells) == len(cells) and len(next_cells) >= 3
        previous_width = len(previous_nonempty.split("\t")) if previous_nonempty else 0
        starts_table = previous_nonempty is None or previous_nonempty.lstrip().startswith("[Feuille :") or previous_width != len(cells)
        if enough_cells and mostly_filled and distinct_labels and mostly_text and has_header_label and next_row_matches and starts_table:
            ranges.append((offset, offset + len(raw)))
        previous_nonempty = raw
        offset += len(line)
    return ranges


def _tabular_non_entity_cell_ranges(text: str) -> list[tuple[int, int]]:
    """Exclude NER from cells under clearly non-identity accounting columns.

    The decision is based on each table's own header and column position,
    not on the content or capitalization of individual data values.
    """
    lines = text.splitlines(keepends=True)
    header_ranges = _tabular_header_ranges(text)
    header_starts = {start for start, _ in header_ranges}
    non_entity_headers = {
        # Accounting values and transaction metadata are not identity fields.
        "date", "date operation", "date de piece", "date piece", "date valeur",
        "date comptable", "date ecriture", "date d operation",
        "journal", "journal code", "journal libelle", "code journal", "code jrnl",
        "numero", "numero de piece", "num piece", "piece", "reference piece",
        "n compte", "n° compte", "numero compte", "numero de compte", "n° de compte", "numero de compte general",
        "reference", "ref", "mouvement", "libelle mouvement",
        "mvt debit", "mvt credit", "mvt. debit", "mvt. credit",
        "mouv debit", "mouv credit", "mouv. debit", "mouv. credit",
        "mouvement debit", "mouvement credit",
        "solde debit", "solde credit", "solde debiteur", "solde crediteur",
        "solde deb.", "solde cred.", "debit n-1", "credit n-1",
        "debit n 1", "credit n 1", "debit exercice precedent",
        "credit exercice precedent", "debit exercice anterieur",
        "credit exercice anterieur", "debit anterieur", "credit anterieur",
        # Descriptive columns are deliberately kept eligible for identity detection:
        # they commonly contain customer, supplier, company or contact names.
        # Only columns whose meaning is clearly structural or numeric are excluded.
        "nature", "solde", "solde debiteur", "solde crediteur",
        "debit", "credit", "montant", "montant debit", "montant credit",
        "total", "report", "report a", "report a nouveau",
        "numero de compte", "compte", "compte general", "code", "code compte",
    }

    def normalize(value: str) -> str:
        value = unicodedata.normalize("NFKD", value.casefold())
        return "".join(char for char in value if not unicodedata.combining(char)).strip()

    ranges: list[tuple[int, int]] = []
    offset = 0
    excluded_columns: set[int] = set()
    in_table = False
    for line in lines:
        raw = line.rstrip("\r\n")
        stripped = raw.strip()
        if offset in header_starts and not stripped.startswith("[Feuille :"):
            cells = raw.split("\t")
            excluded_columns = {
                index for index, cell in enumerate(cells)
                if normalize(cell) in non_entity_headers
            }
            in_table = True
            offset += len(line)
            continue
        if stripped.startswith("[Feuille :"):
            in_table = False
            excluded_columns = set()
        elif not stripped:
            in_table = False
            excluded_columns = set()
        elif in_table:
            cells = raw.split("\t")
            if len(cells) <= 1:
                in_table = False
                excluded_columns = set()
            else:
                cell_offset = offset
                for index, cell in enumerate(cells):
                    if index in excluded_columns and cell.strip():
                        leading = len(cell) - len(cell.lstrip())
                        trailing = len(cell.rstrip())
                        ranges.append((cell_offset + leading, cell_offset + trailing))
                    cell_offset += len(cell) + 1
        offset += len(line)
    return ranges


def _overlaps_ranges(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start < range_end and range_start < end for range_start, range_end in ranges)


def _titlecase_uppercase_tokens(text: str) -> tuple[str, list[int]]:
    """Create an NER-friendly view of all-caps tokens and map offsets back."""
    output: list[str] = []
    source_offsets: list[int] = []
    cursor = 0
    for match in re.finditer(r"\S+", text):
        output.append(text[cursor:match.start()])
        source_offsets.extend(range(cursor, match.start()))
        token = match.group()
        letters = [char for char in token if char.isalpha()]
        if letters and all(char == char.upper() for char in letters):
            converted_chars = []
            seen_letter = False
            for char in token:
                if char.isalpha():
                    converted_chars.append(char.upper() if not seen_letter else char.lower())
                    seen_letter = True
                else:
                    converted_chars.append(char)
            converted = "".join(converted_chars)
        else:
            converted = token
        output.append(converted)
        source_offsets.extend(
            min(match.start() + index, match.end() - 1)
            for index in range(len(converted))
        )
        cursor = match.end()
    output.append(text[cursor:])
    source_offsets.extend(range(cursor, len(text)))
    return "".join(output), source_offsets


def _detect_with_french_ner(text: str) -> list[Detection]:
    """Run French NER while excluding table headers and normalizing all-caps names."""
    nlp = _load_french_ner()
    if nlp is None:
        return []

    label_mapping = {
        "PER": ("PERSON", 0.82),
        "PERSON": ("PERSON", 0.82),
        "ORG": ("COMPANY_NAME", 0.80),
        "LOC": ("LOCATION", 0.74),
        "GPE": ("LOCATION", 0.74),
        "FAC": ("LOCATION", 0.74),
    }
    header_ranges = _tabular_header_ranges(text)
    non_entity_cell_ranges = _tabular_non_entity_cell_ranges(text)
    non_entity_labels = {
        "siren", "siret", "tva", "iban", "euid", "rcs",
        "nom", "prenom", "prénom", "adresse", "personnes", "entreprises",
        "identifiants invalides", "société", "societe", "fictive",
        "document", "référence", "reference", "sas", "sarl", "conditions",
        "raison", "coordonnées", "coordonnees", "eur", "eur ht", "ht",
        "pas", "faux siret", "numéro", "numero", "monsieur", "madame",
        "rcs de nanterre", "rcs de paris", "rcs de lyon",
    }
    company_prefix = re.compile(r"(?i)^(?:société|societe|entreprise|établissement|etablissement)\s+")
    person_prefix = re.compile(r"(?i)^(?:m\.?|mme\.?|mr\.?|monsieur|madame)\s+")

    def collect(doc, offset_map: list[int] | None = None, uppercase_only: bool = False) -> list[Detection]:
        output: list[Detection] = []
        for entity in doc.ents:
            start, end = entity.start_char, entity.end_char
            if offset_map is not None:
                if start >= len(offset_map) or end <= 0:
                    continue
                start = offset_map[start]
                end = offset_map[end - 1] + 1
            if start < 0 or end > len(text) or start >= end:
                continue
            original = text[start:end]
            letters = [char for char in original if char.isalpha()]
            if uppercase_only and (not letters or not all(char == char.upper() for char in letters)):
                continue
            if _overlaps_ranges(start, end, header_ranges) or _overlaps_ranges(start, end, non_entity_cell_ranges):
                continue
            raw_text = original.splitlines()[0].strip()
            entity_type, confidence = label_mapping.get(entity.label_, (None, 0.0))
            company_match = company_prefix.match(raw_text)
            person_match = person_prefix.match(raw_text)
            leading = len(original) - len(original.lstrip())
            if company_match:
                raw_text = raw_text[company_match.end():].strip(" «»\"")
                leading += company_match.end()
                entity_type = "COMPANY_NAME"
            elif person_match:
                raw_text = raw_text[person_match.end():].strip()
                leading += person_match.end()
            normalized_text = " ".join(raw_text.casefold().split()).strip(" :;,.")
            accounting_description = re.compile(
                r"(?i)^(?:fournitures(?: de bureau)?|prestations?(?: de conseil)?|"
                r"r[eè]glement fournitures|achat de mat[eé]riel|op[eé]rations diverses|"
                r"honoraires|banque|capital|associ[eé]|cotisations(?: sociales)?|"
                r"r[eè]mun[eé]ration(?: mensuelle)?|tva collect[eé]e)$"
            )
            if (
                entity_type is None
                or not normalized_text
                or normalized_text in non_entity_labels
                or accounting_description.fullmatch(raw_text)
            ):
                continue
            if entity_type == "LOCATION":
                continue
            actual_start = start + leading
            output.append(Detection(
                entity_type=entity_type,
                start=actual_start,
                end=actual_start + len(raw_text),
                text=raw_text,
                confidence=confidence,
                recognizer=f"spacy_fr_core_news_sm_{entity.label_.lower()}" + ("_case_normalized" if uppercase_only else ""),
            ))
        return output

    detections = collect(nlp(text))
    normalized_text, offset_map = _titlecase_uppercase_tokens(text)
    if normalized_text != text:
        detections.extend(collect(nlp(normalized_text), offset_map, uppercase_only=True))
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
        compact = re.sub(r"\s+", "", value).upper()
        return _iban_valid(value) or bool(re.search(r"(?:X{2,}|\*{2,})", compact))
    if entity_type == "SIREN":
        return len(_digits(value)) == 9 and _luhn_valid(value)
    if entity_type == "SIRET":
        digits = _digits(value)
        return len(digits) == 14 and _luhn_valid(digits)
    if entity_type == "VAT_NUMBER" and value.upper().replace(" ", "").startswith("FR"):
        return _valid_french_vat(value)
    return True


def _is_fec_text(text: str) -> bool:
    """Identify a French FEC whether extracted from text, CSV or an XLSX sheet."""
    required = {
        "journalcode", "ecriturenum", "ecrituredate", "comptenum",
        "ecriturelib", "debit", "credit",
    }
    for line in text.splitlines():
        stripped = line.strip().lstrip("\ufeff")
        if not stripped or (stripped.startswith("[Feuille :") and stripped.endswith("]")):
            continue
        # Extraction normalizes delimited files to tabs, but accept common
        # FEC separators too so direct text input is handled consistently.
        separator = max(("\t", "|", ";"), key=lambda item: stripped.count(item))
        columns = {
            unicodedata.normalize("NFKD", value.strip().casefold())
            .encode("ascii", "ignore").decode("ascii")
            for value in stripped.split(separator)
        }
        if required.issubset(columns):
            return True
        # The first non-sheet line is the table header. Do not classify a
        # later narrative line as a FEC header.
        return False
    return False


def _detect_fec_contextual_names(text: str) -> list[Detection]:
    """Detect names in FEC fields using explicit semantic context, independent of case."""
    detections: list[Detection] = []
    person_context = re.compile(
        r"(?i)\b(?:capital|g[eé]rant(?:e)?|associ[eé](?:e)?|r[eé]mun[eé]ration\s+g[eé]rant(?:e)?)\s+"
        r"(?!EURL\b|SARL\b|SASU?\b)"
        r"([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]+(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]+){1,2})"
    )
    company_prefix = re.compile(
        r"(?i)\b((?:EURL|SARL|SASU?|SA|SNC|SCI|SCOP|SELARL|SELAS)\s+"
        r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*){0,5})"
    )
    company_context = re.compile(
        r"(?i)\b(?:client|fournisseur|capital)\s+"
        r"([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ&'’.-]*(?:\s+(?:de|du|des|la|le|les|et)\s+[A-ZÀ-ÖØ-Þ]?[A-Za-zÀ-ÖØ-öø-ÿ'-]+|\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ&'’.-]*){0,5})"
    )
    company_suffix = re.compile(
        r"(?i)\b(?:client|fournisseur)\s+"
        r"([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ&'’.-]*(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ&'’.-]*){0,4}\s+"
        r"(?:SASU?|SARL|EURL|SA|SNC|SCI|SCOP|SELARL|SELAS)\b)"
    )
    company_suffix_without_context = re.compile(
        r"\b([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*"
        r"(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*){0,4}\s+"
        r"(?:SASU?|SARL|EURL|SA|SNC|SCI|SCOP|SELARL|SELAS)\b)"
    )
    person_in_description = re.compile(
        r"(?:^|[-–:]\s*)(?!(?:contact|interlocuteur|dossier|paie|salaire|honoraires|mission)\b)"
        r"(?:M(?:me|lle|r)?\.?\s+|Me\s+)?("
        r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30}\s+"
        r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30})\b"
    )
    person_context_in_description = re.compile(
        r"(?i)\b(?:contact|interlocuteur|dossier|salari[ée](?:e)?|"
        r"paie|salaire|virement\s+salaire|honoraires|mission)\s*"
        r"[:：-]?\s*(?:M(?:me|lle|r)?\.?\s+|Me\s+)?("
        r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30}\s+"
        r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]{1,30})\b"
    )
    person_single_context = re.compile(
        r"(?i)\b(?:g[eé]rant(?:e)?)\s+([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]{1,30})\b"
    )
    company_invoice_context = re.compile(
        r"(?i)\b(?:facture|facturation|paiement)\s+(?:de\s+)?"
        r"([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&'’.-]*){0,4})"
    )
    cabinet_context = re.compile(
        r"(?i)\b(Cabinet\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ&'’.-]*(?:\s+(?:&|et)\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]+)?)"
    )
    institution_prefix = re.compile(
        r"(?i)\b((?:CHU|URSSAF)\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]*(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]*){0,3})"
    )
    offset = 0
    lines = text.splitlines(keepends=True)
    header_skipped = False
    for line in lines:
        stripped_line = line.strip()
        if stripped_line.startswith("[Feuille :") and stripped_line.endswith("]"):
            offset += len(line)
            continue
        if not header_skipped:
            offset += len(line)
            if stripped_line:
                header_skipped = True
            continue
        row = line.rstrip("\r\n").split("\t")
        # FEC CompteLib, CompAuxLib and EcritureLib are columns 5, 7 and 10.
        for column_index in (5, 7, 10):
            if column_index >= len(row):
                continue
            field_start = offset + sum(len(value) + 1 for value in row[:column_index])
            value = row[column_index]
            if not value:
                continue
            if column_index == 7:
                # CompAuxLib identifies the third party; only ORG spans are
                # meaningful here. Ignore PER/LOC spans from nearby places.
                for item in _detect_with_french_ner(value):
                    if item.entity_type != "COMPANY_NAME":
                        continue
                    candidate = re.sub(r"(?i)\s+compte\s+pro$", "", item.text).strip()
                    if candidate:
                        detections.append(Detection(
                            entity_type="COMPANY_NAME",
                            start=field_start + item.start,
                            end=field_start + item.start + len(candidate),
                            text=candidate,
                            confidence=item.confidence,
                            recognizer=item.recognizer,
                        ))
            if column_index in (7, 10):
                # Third-party and entry labels may both contain legal company names.
                # Scan every occurrence so repeated references reuse one project pseudonym.
                for match in company_suffix_without_context.finditer(value):
                    start, end = match.span(1)
                    candidate = match.group(1).strip()
                    # Accounting labels such as "FACTURE CLIENT" are not part
                    # of the legal name. Keep the span aligned to the company.
                    leading_context = re.match(
                        r"(?i)^(?:(?:facture|paiement|virement)\\s+)?"
                        r"(?:client|fournisseur)\\s+",
                        candidate,
                    )
                    if leading_context:
                        start += leading_context.end()
                        candidate = candidate[leading_context.end():].strip()
                    if not candidate:
                        continue
                    detections.append(Detection(
                        entity_type="COMPANY_NAME",
                        start=field_start + start,
                        end=field_start + start + len(candidate),
                        text=candidate,
                        confidence=0.93,
                        recognizer="fec_company_legal_suffix_without_context_regex",
                    ))
            fec_patterns = [
                (person_context, "PERSON", "fec_person_context_regex", 0.90),
                (person_single_context, "PERSON", "fec_person_single_context_regex", 0.88),
                (company_prefix, "COMPANY_NAME", "fec_company_legal_form_regex", 0.93),
                (company_context, "COMPANY_NAME", "fec_company_context_regex", 0.90),
                (company_suffix, "COMPANY_NAME", "fec_company_legal_suffix_regex", 0.93),
                (company_invoice_context, "COMPANY_NAME", "fec_company_invoice_context_regex", 0.88),
                (cabinet_context, "COMPANY_NAME", "fec_cabinet_context_regex", 0.90),
                (institution_prefix, "COMPANY_NAME", "fec_institution_context_regex", 0.93),
            ]
            if column_index == 10:
                fec_patterns.extend([
                    (person_context_in_description, "PERSON", "fec_person_description_context_regex", 0.94),
                    (person_in_description, "PERSON", "fec_person_description_regex", 0.88),
                ])
            for pattern, entity_type, recognizer, confidence in fec_patterns:
                for match in pattern.finditer(value):
                    start, end = match.span(1)
                    candidate = match.group(1).strip()
                    if candidate.split() and candidate.split()[0].casefold() in {"client", "fournisseur"}:
                        continue
                    detections.append(Detection(
                        entity_type=entity_type,
                        start=field_start + start,
                        end=field_start + end,
                        text=candidate,
                        confidence=confidence,
                        recognizer=recognizer,
                    ))
        offset += len(line)
    return detections


def detect_entities(text: str, confidence_threshold: float = 0.7) -> list[Detection]:
    is_fec = _is_fec_text(text)
    header_ranges = _tabular_header_ranges(text)
    non_entity_cell_ranges = _tabular_non_entity_cell_ranges(text)
    found: list[Detection] = []
    for entity_type, pattern, confidence, recognizer in PATTERNS:
        if is_fec and entity_type == "COMPANY_NAME":
            continue
        for match in pattern.finditer(text):
            # Capture only the identifier/name when a contextual prefix is used.
            if match.lastindex and (entity_type in {"PERSON", "EUID"} or recognizer in {"company_context_regex", "company_role_context_regex", "employee_id_context_regex"}):
                start, end = match.span(1)
            else:
                start, end = match.span()
            candidate = text[start:end].strip().rstrip(".,;:")
            if recognizer in {"company_context_regex", "company_legal_form_regex"}:
                # Remove customer/supplier labels from captured company names.
                nested_context = re.search(
                    r"(?i)\b(?:fournisseur|client)\b\s*[:：]?\s*",
                    candidate,
                )
                if nested_context:
                    start += nested_context.end()
                    candidate = candidate[nested_context.end():].strip()
                    end = start + len(candidate)
            if _overlaps_ranges(start, end, header_ranges) or _overlaps_ranges(start, end, non_entity_cell_ranges):
                continue
            if is_fec and recognizer == "unlabelled_full_name_heuristic":
                continue
            if is_fec and entity_type == "COMPANY_NAME":
                prefix = re.match(r"(?i)^(?:client|fournisseur|capital)\s+", candidate)
                if prefix:
                    start += prefix.end()
                    candidate = candidate[prefix.end():].strip()
                if not candidate:
                    continue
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
            if entity_type in {"SIREN", "SIRET"}:
                # Do not extract digit runs from inside an IBAN-shaped value,
                # even when that IBAN fails its checksum.
                iban_like = re.compile(r"(?i)\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]){11,30}\b")
                if any(
                    iban_match.start() <= start and end <= iban_match.end()
                    for iban_match in iban_like.finditer(text)
                ):
                    continue
            # Reject generic headings, legal labels and one-letter fragments
            # accidentally captured after a company-context cue.
            normalized_candidate = " ".join(candidate.casefold().split()).strip(" :;,.-")
            if recognizer == "company_context_regex" and (
                len(normalized_candidate) < 3
                or normalized_candidate in {
                    "fictive", "raison", "société", "societe", "entreprise",
                    "document", "conditions", "coordonnées", "coordonnees",
                    "numéro", "numero", "s",
                }
            ):
                continue
            if (
                recognizer == "unlabelled_full_name_heuristic"
                and normalized_candidate in {"les jardins", "les jardins du"}
            ):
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

    # FEC column headers and accounting labels are poor NER input: use only
    # contextual name rules for those files, while keeping structured regexes.
    if is_fec:
        found.extend(
            item for item in _detect_fec_contextual_names(text)
            if item.confidence >= confidence_threshold
        )
    else:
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
