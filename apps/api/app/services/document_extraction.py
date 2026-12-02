import csv
import io
from pathlib import PurePath

from openpyxl import load_workbook


MAX_EXTRACTED_TEXT_BYTES = 20 * 1024 * 1024


def _decode_text(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252")


def _extract_csv(content: bytes) -> str:
    decoded = _decode_text(content)
    sample = decoded[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\\t|")
    except csv.Error:
        dialect = csv.excel
    rows = csv.reader(io.StringIO(decoded), dialect, strict=True)
    return "\\n".join("\\t".join(cell.strip() for cell in row) for row in rows)


def _extract_xlsx(content: bytes) -> str:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sections = []
    try:
        for worksheet in workbook.worksheets:
            lines = [f"[Feuille : {worksheet.title}]"]
            for row in worksheet.iter_rows(values_only=True):
                values = ["" if value is None else str(value).strip() for value in row]
                while values and not values[-1]:
                    values.pop()
                if any(values):
                    lines.append("\\t".join(values))
            if len(lines) > 1:
                sections.append("\\n".join(lines))
    finally:
        workbook.close()
    return "\\n\\n".join(sections)


def extract_document_text(filename: str, content: bytes) -> str:
    extension = PurePath(filename.lower()).suffix
    if extension == ".txt":
        text = _decode_text(content)
    elif extension == ".csv":
        text = _extract_csv(content)
    elif extension == ".xlsx":
        text = _extract_xlsx(content)
    else:
        raise ValueError("Unsupported document format")

    text = text.replace("\\x00", "").replace("\\r\\n", "\\n").replace("\\r", "\\n")
    text = "\\n".join(line.rstrip() for line in text.split("\\n")).strip()
    if not text:
        raise ValueError("No text content could be extracted from the document")
    if len(text.encode("utf-8")) > MAX_EXTRACTED_TEXT_BYTES:
        raise ValueError("Extracted text exceeds the 20 MB safety limit")
    return text
