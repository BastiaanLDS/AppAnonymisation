import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Detection:
    entity_type: str
    start: int
    end: int
    text: str
    confidence: float
    recognizer: str


PATTERNS = (
    ("EMAIL_ADDRESS", re.compile(r"(?i)\\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\\.[A-Z]{2,}\\b"), 0.99, "email_regex"),
    ("PHONE_NUMBER", re.compile(r"(?<!\\w)(?:\\+33[ .-]?|0)[1-9](?:[ .-]?\\d{2}){4}(?!\\w)"), 0.95, "phone_fr_regex"),
    ("PERSON", re.compile(r"(?im)^\\s*nom\\s*:\\s*([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:[ -][A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){1,3})\\s*$"), 0.85, "labelled_name_fr_regex"),
)


def detect_entities(text: str, confidence_threshold: float = 0.7) -> list[Detection]:
    found = []
    for entity_type, pattern, confidence, recognizer in PATTERNS:
        for match in pattern.finditer(text):
            if entity_type == "PERSON":
                start, end = match.span(1)
            else:
                start, end = match.span()
            if confidence >= confidence_threshold:
                found.append(Detection(
                    entity_type=entity_type,
                    start=start,
                    end=end,
                    text=text[start:end],
                    confidence=confidence,
                    recognizer=recognizer,
                ))
    found.sort(key=lambda item: (item.start, -(item.end-item.start)))
    accepted = []
    for item in found:
        if accepted and item.start < accepted[-1].end:
            continue
        accepted.append(item)
    return accepted
