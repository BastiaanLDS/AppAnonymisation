"""Cell-preserving XLSX anonymization based on reviewed extraction offsets."""

from __future__ import annotations

import io
from dataclasses import dataclass

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from app.domain.enums import EntityStatus


@dataclass(frozen=True)
class XlsxCellSpan:
    sheet_name: str
    coordinate: str
    start: int
    end: int
    leading_whitespace: int
    is_formula: bool


def _canonical_xlsx_and_spans(content: bytes) -> tuple[str, list[XlsxCellSpan]]:
    """Rebuild the exact text representation used by document extraction."""
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    formula_workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    sections: list[str] = []
    spans: list[XlsxCellSpan] = []
    offset = 0
    try:
        for worksheet in workbook.worksheets:
            lines = [f"[Feuille : {worksheet.title}]"]
            row_values: list[list[tuple[str, str, bool, int]]] = []
            formula_sheet = formula_workbook[worksheet.title]
            for row_index, row in enumerate(worksheet.iter_rows(), start=1):
                cells: list[tuple[str, str, bool, int]] = []
                for column_index, cell in enumerate(row, start=1):
                    value = "" if cell.value is None else str(cell.value).strip()
                    raw_value = "" if cell.value is None else str(cell.value)
                    leading = len(raw_value) - len(raw_value.lstrip())
                    coordinate = f"{get_column_letter(column_index)}{row_index}"
                    is_formula = formula_sheet[coordinate].data_type == "f"
                    cells.append((value, coordinate, is_formula, leading))
                while cells and not cells[-1][0]:
                    cells.pop()
                if any(item[0] for item in cells):
                    row_values.append(cells)
                    lines.append("\t".join(item[0] for item in cells))

            if len(lines) <= 1:
                continue
            section = "\n".join(lines)
            sections.append(section)
            # The sheet marker is part of extracted text but is never editable.
            offset += len(lines[0]) + 1
            for cells, line in zip(row_values, lines[1:]):
                cursor = offset
                for value, coordinate, is_formula, leading in cells:
                    spans.append(
                        XlsxCellSpan(
                            sheet_name=worksheet.title,
                            coordinate=coordinate,
                            start=cursor,
                            end=cursor + len(value),
                            leading_whitespace=leading,
                            is_formula=is_formula,
                        )
                    )
                    cursor += len(value) + 1
                offset += len(line) + 1
            offset += 1
    finally:
        workbook.close()
        formula_workbook.close()

    canonical = "\n\n".join(sections)
    canonical = canonical.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    canonical = "\n".join(line.rstrip() for line in canonical.split("\n")).strip()
    return canonical, spans


def render_anonymized_xlsx(
    original_bytes: bytes,
    extracted_text: str,
    entities: list[object],
) -> tuple[bytes, int]:
    """Replace reviewed entities inside string cells, retaining workbook structure.

    Formula cells and non-string cells are never modified. An entity must map
    wholly to one text cell; ambiguous cross-cell offsets fail closed.
    """
    canonical, spans = _canonical_xlsx_and_spans(original_bytes)
    if canonical != extracted_text:
        raise ValueError(
            "XLSX extraction no longer matches the original file; re-extract and review the document"
        )

    workbook = load_workbook(io.BytesIO(original_bytes), data_only=False)
    replacements: dict[tuple[str, str], list[tuple[int, int, str]]] = {}
    try:
        for entity in entities:
            if entity.status not in {EntityStatus.ACCEPTED, EntityStatus.EDITED}:
                continue
            if not entity.replacement:
                raise ValueError(f"Entity {entity.id} has no pseudonym replacement")
            start, end = entity.char_start, entity.char_end
            if start < 0 or end <= start or end > len(canonical):
                raise ValueError(f"Entity {entity.id} has invalid character offsets")
            if canonical[start:end] != entity.surface_text:
                raise ValueError(
                    f"Entity {entity.id} no longer matches the extracted text; review is required"
                )

            matching = [
                span for span in spans
                if span.start <= start and end <= span.end
            ]
            if len(matching) != 1:
                raise ValueError(
                    f"Entity {entity.id} does not belong to a single XLSX cell; review is required"
                )
            span = matching[0]
            if span.is_formula:
                raise ValueError(f"Entity {entity.id} points to a formula cell; review is required")
            replacements.setdefault((span.sheet_name, span.coordinate), []).append(
                (
                    span.leading_whitespace + start - span.start,
                    span.leading_whitespace + end - span.start,
                    entity.replacement,
                )
            )

        replaced_count = 0
        for (sheet_name, coordinate), cell_replacements in replacements.items():
            cell = workbook[sheet_name][coordinate]
            if not isinstance(cell.value, str):
                raise ValueError("Reviewed entity does not map to a text cell")
            value = cell.value
            cell_replacements.sort(key=lambda item: (item[0], item[1]))
            previous_end = -1
            for start, end, _ in cell_replacements:
                if start < previous_end:
                    raise ValueError("Overlapping reviewed entities cannot be anonymized safely")
                previous_end = end
            for start, end, replacement in reversed(cell_replacements):
                value = value[:start] + replacement + value[end:]
                replaced_count += 1
            cell.value = value

        output = io.BytesIO()
        workbook.save(output)
        return output.getvalue(), replaced_count
    finally:
        workbook.close()
