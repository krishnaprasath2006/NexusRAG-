import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class SourceUnit:
    text: str
    page_number: int | None = None
    section: str | None = None
    source_row: int | None = None


def parse_document(path: Path, extension: str) -> list[SourceUnit]:
    extension = extension.lower()
    if extension == ".pdf":
        import pymupdf

        units = []
        with pymupdf.open(path) as pdf:
            for index, page in enumerate(pdf, start=1):
                text = page.get_text("text").strip()
                if text:
                    units.append(SourceUnit(text=text, page_number=index))
        if not units:
            raise ValueError("This PDF contains no selectable text; OCR is not enabled.")
        return units
    if extension == ".docx":
        from docx import Document as WordDocument

        doc = WordDocument(path)
        units: list[SourceUnit] = []
        section = "Document"
        for index, paragraph in enumerate(doc.paragraphs, start=1):
            text = paragraph.text.strip()
            if not text:
                continue
            if paragraph.style and paragraph.style.name.lower().startswith("heading"):
                section = text[:300]
            units.append(SourceUnit(text=text, section=section if section != "Document" else f"Paragraph {index}"))
        for table_index, table in enumerate(doc.tables, start=1):
            for row_index, row in enumerate(table.rows, start=1):
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    units.append(SourceUnit(text=" | ".join(cells), section=f"Table {table_index}", source_row=row_index))
        return _require_text(units)
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if extension in {".txt", ".md"}:
        units = []
        heading = "Document"
        for index, block in enumerate(re.split(r"\n\s*\n", raw), start=1):
            block = block.strip()
            if not block:
                continue
            for line in block.splitlines():
                match = re.match(r"^#{1,6}\s+(.+?)\s*#*$", line.strip())
                if match:
                    heading = match.group(1)[:300]
                    break
            units.append(SourceUnit(text=block, section=heading if heading != "Document" else f"Paragraph {index}"))
        return _require_text(units)
    if extension == ".csv":
        units = []
        reader = csv.reader(io.StringIO(raw))
        try:
            headers = next(reader)
        except StopIteration:
            raise ValueError("The CSV file is empty.") from None
        if not headers or len(headers) > 100:
            raise ValueError("The CSV header is missing or too wide (maximum 100 columns).")
        for row_index, row in enumerate(reader, start=2):
            if row_index > 100_002:
                raise ValueError("CSV exceeds the 100,000 row processing limit.")
            cells = [f"{headers[i]}: {value}" for i, value in enumerate(row[: len(headers)]) if value.strip()]
            if cells:
                units.append(SourceUnit(text="; ".join(cells), section="CSV row", source_row=row_index))
        return _require_text(units)
    raise ValueError("Unsupported document type.")


def _require_text(units: list[SourceUnit]) -> list[SourceUnit]:
    if not units:
        raise ValueError("No readable text was found in this document.")
    return units
