"""Structured CSV/FEC anonymization while preserving tabular data."""

import csv
import io
from dataclasses import dataclass

from app.domain.enums import EntityStatus


@dataclass(frozen=True)
class CsvCellSpan:
    row_index: int
    column_index: int
    start: int
    end: int
    leading_whitespace: int


def _decode_csv(content: bytes) -> tuple[str, str, bool]:
    has_bom = content.startswith(b"\\xef\\xbb\\xbf")
    try:
        return content.decode("utf-8-sig"), "utf-8", has_bom
    except UnicodeDecodeError:
        try:
            return content.decode("cp1252"), "cp1252", False
        except UnicodeDecodeError:
            raise ValueError("CSV files must use UTF-8 or Windows-1252 encoding") from None


def _detect_dialect(text: str) -> csv.Dialect:
    try:
        return csv.Sniffer().sniff(text[:8192], delimiters=",;\\t|")
    except csv.Error:
        return csv.excel


def _canonical_text_and_spans(rows: list[list[str]]) -> tuple[str, list[list[CsvCellSpan]]]:
    lines: list[str] = []
    all_spans: list[list[CsvCellSpan]] = []
    offset = 0
    for row in rows:
        cells: list[str] = []
        spans: list[CsvCellSpan] = []
        for column_index, raw_value in enumerate(row):
            value = raw_value.strip()
            leading = len(raw_value) - len(raw_value.lstrip())
            start = offset + sum(len(cell) + 1 for cell in cells)
            cells.append(value)
            spans.append(
                CsvCellSpan(
                    row_index=len(all_spans),
                    column_index=column_index,
                    start=start,
                    end=start + len(value),
                    leading_whitespace=leading,
                )
            )
        line = "\\t".join(cells).rstrip()
        lines.append(line)
        all_spans.append(spans)
        offset += len(line) + 1
    canonical = "\\n".join(lines)
    # Match extract_document_text's outer/line normalization exactly.
    canonical = canonical.replace("\\x00", "").replace("\\r\\n", "\\n").replace("\\r", "\\n")
    canonical = "\\n".join(line.rstrip() for line in canonical.split("\\n")).strip()
    return canonical, all_spans


def render_anonymized_csv(
    original_bytes: bytes,
    extracted_text: str,
    entities: list[object],
) -> tuple[bytes, int]:
    """Apply reviewed entity spans to CSV cells and return a valid CSV file.

    Entity offsets refer to the canonical tab-separated extraction text. Only
    ACCEPTED and EDITED spans are applied; other cell values remain unchanged.
    """
    decoded, encoding, has_bom = _decode_csv(original_bytes)
    dialect = _detect_dialect(decoded)
    try:
        rows = list(csv.reader(io.StringIO(decoded, newline=""), dialect, strict=True))
    except csv.Error:
        raise ValueError("Invalid CSV structure") from None
    if not rows:
        raise ValueError("CSV file is empty")

    canonical, spans_by_row = _canonical_text_and_spans(rows)
    if canonical != extracted_text:
        raise ValueError("CSV extraction no longer matches the original file; re-extract and review the document")

    replacements: dict[tuple[int, int], list[tuple[int, int, str]]] = {}
    for entity in entities:
        if entity.status not in {EntityStatus.ACCEPTED, EntityStatus.EDITED}:
            continue
        if not entity.replacement:
            raise ValueError(f"Entity {entity.id} has no pseudonym replacement")
        start, end = entity.char_start, entity.char_end
        if start < 0 or end <= start or end > len(canonical):
            raise ValueError(f"Entity {entity.id} has invalid character offsets")
        if canonical[start:end] != entity.surface_text:
            raise ValueError(f"Entity {entity.id} no longer matches the extracted text; review is required")

        matching_span = None
        for row_spans in spans_by_row:
            for span in row_spans:
                if span.start <= start and end <= span.end:
                    matching_span = span
                    break
            if matching_span is not None:
                break
        if matching_span is None:
            raise ValueError(f"Entity {entity.id} crosses a CSV cell boundary; review is required")

        cell_key = (matching_span.row_index, matching_span.column_index)
        local_start = matching_span.leading_whitespace + start - matching_span.start
        local_end = matching_span.leading_whitespace + end - matching_span.start
        replacements.setdefault(cell_key, []).append((local_start, local_end, entity.replacement))

    replaced_count = 0
    for (row_index, column_index), cell_replacements in replacements.items():
        value = rows[row_index][column_index]
        cell_replacements.sort(key=lambda item: (item[0], item[1]))
        previous_end = -1
        for start, end, _ in cell_replacements:
            if start < previous_end:
                raise ValueError("Overlapping reviewed entities cannot be anonymized safely")
            previous_end = end
        for start, end, replacement in reversed(cell_replacements):
            value = value[:start] + replacement + value[end:]
            replaced_count += 1
        rows[row_index][column_index] = value

    output = io.StringIO(newline="")
    writer = csv.writer(
        output,
        delimiter=dialect.delimiter,
        quotechar=dialect.quotechar,
        escapechar=dialect.escapechar,
        doublequote=dialect.doublequote,
        quoting=dialect.quoting,
        lineterminator=getattr(dialect, "lineterminator", "\\r\\n"),
    )
    writer.writerows(rows)
    encoded = output.getvalue().encode(encoding)
    if has_bom:
        encoded = b"\\xef\\xbb\\xbf" + encoded
    return encoded, replaced_count
