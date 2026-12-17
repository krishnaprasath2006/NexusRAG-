from pathlib import Path

import pymupdf
from docx import Document as WordDocument

from app.ingestion.chunking import make_chunks
from app.ingestion.parsers import parse_document


def test_pdf_keeps_real_one_based_page_reference(tmp_path: Path):
    path = tmp_path / "sample.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "A synthetic readiness probe returns HTTP 503 when the upstream is unhealthy.")
    pdf.save(path)
    pdf.close()

    units = parse_document(path, ".pdf")
    assert len(units) == 1
    assert units[0].page_number == 1
    assert "readiness probe" in units[0].text


def test_docx_heading_is_preserved_as_section(tmp_path: Path):
    path = tmp_path / "sample.docx"
    doc = WordDocument()
    doc.add_heading("Queue recovery", level=1)
    doc.add_paragraph("Check the worker heartbeat before changing concurrency.")
    doc.save(path)

    units = parse_document(path, ".docx")
    passage = next(unit for unit in units if "heartbeat" in unit.text)
    assert passage.section == "Queue recovery"


def test_csv_references_header_and_real_row(tmp_path: Path):
    path = tmp_path / "sample.csv"
    path.write_text("service,owner\nsearch,platform\nalerts,operations\n", encoding="utf-8")
    units = parse_document(path, ".csv")
    assert units[0].source_row == 2
    assert "service: search" in units[0].text
    assert units[1].source_row == 3


def test_chunker_keeps_source_page_and_overlap():
    from app.ingestion.parsers import SourceUnit

    unit = SourceUnit(text=("alpha beta gamma delta " * 100), page_number=7, section="Readiness")
    chunks = make_chunks([unit], target_chars=500, overlap_chars=80)
    assert len(chunks) > 1
    assert all(item.page_number == 7 and item.section == "Readiness" for item in chunks)
    assert len(chunks[0].text) <= 500
    assert chunks[0].text[-25:] in chunks[1].text


def test_empty_or_scanned_pdf_is_reported_not_fabricated(tmp_path: Path):
    path = tmp_path / "blank.pdf"
    pdf = pymupdf.open()
    pdf.new_page()
    pdf.save(path)
    pdf.close()
    try:
        parse_document(path, ".pdf")
        assert False, "Expected OCR-needed error"
    except ValueError as exc:
        assert "OCR is not enabled" in str(exc)
