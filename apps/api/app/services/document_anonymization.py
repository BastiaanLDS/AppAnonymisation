"""Safe text rendering for reviewed pseudonymized entities."""
from app.domain.enums import EntityStatus
from app.models.entity import Entity


def render_anonymized_text(source_text: str, entities: list[Entity]) -> str:
    """Replace only accepted/edited spans, preserving all other text verbatim."""
    replacements = []
    for entity in entities:
        if entity.status not in {EntityStatus.ACCEPTED, EntityStatus.EDITED}:
            continue
        if not entity.replacement:
            raise ValueError(f"Entity {entity.id} has no pseudonym replacement")
        start, end = entity.char_start, entity.char_end
        if start < 0 or end <= start or end > len(source_text):
            raise ValueError(f"Entity {entity.id} has invalid character offsets")
        if source_text[start:end] != entity.surface_text:
            raise ValueError(
                f"Entity {entity.id} no longer matches the extracted text; review is required"
            )
        replacements.append((start, end, entity.replacement))

    replacements.sort(key=lambda item: (item[0], item[1]))
    previous_end = -1
    for start, end, _ in replacements:
        if start < previous_end:
            raise ValueError("Overlapping reviewed entities cannot be anonymized safely")
        previous_end = end

    result = source_text
    for start, end, replacement in reversed(replacements):
        result = result[:start] + replacement + result[end:]
    return result
