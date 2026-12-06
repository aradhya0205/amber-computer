"""Document extraction (PDF/DOCX/XLSX/CSV), page references, scanned PDFs, upload validation."""
import io

import docx
import openpyxl
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from amber.documents.extract import extract_document, layout_tables
from amber.documents.validation import UploadError, safe_filename, validate_upload


def test_pdf_text_pages_and_tables(demo_files):
    d = extract_document(demo_files / "DEMO_Quote_A_Northwind.pdf")
    assert len(d.pages) == 2
    assert "Northwind Power Systems" in d.pages[0].text
    assert "UL 1778" in d.pages[1].text and "UL 1778" not in d.pages[0].text  # page reference preserved
    rows = [r for t in d.pages[0].tables for r in t]
    assert ["1", "500 kVA UPS system 480V 3-phase", "NW-UPS-500", "4", "$182,000.00", "$728,000.00"] in rows


def test_pdf_table_keeps_empty_cells_aligned(demo_files):
    d = extract_document(demo_files / "DEMO_Spec_TS-DH2-UPS.pdf")
    rows = [r for t in d.pages[0].tables for r in t]
    ts02 = next(r for r in rows if r[0] == "TS-02")
    assert ts02[3] == "" and ts02[4] == "Critical"


def test_scanned_pdf_is_flagged_unreadable(tmp_path):
    p = tmp_path / "scan.pdf"
    c = canvas.Canvas(str(p), pagesize=letter)
    c.rect(50, 50, 400, 600, fill=1)  # an "image" – no text layer
    c.showPage()
    c.save()
    d = extract_document(p)
    assert d.pages[0].readable is False or d.ocr_used
    assert any("OCR" in w or "unreadable" in w.lower() for w in d.warnings)


def test_docx_page_breaks_and_tables(demo_files):
    d = extract_document(demo_files / "DEMO_Quote_D_DeltaRidge.docx")
    assert len(d.pages) == 2
    assert d.page_reference_mode == "approximate"
    assert "Nominal power" in d.pages[1].text
    assert any("four (4)" in r for t in d.pages[0].tables for r in t)


def test_xlsx_sheets_as_pages(demo_files):
    d = extract_document(demo_files / "DEMO_Quote_B_Bluegate.xlsx")
    assert [p.page_label for p in d.pages] == ["Sheet: Quotation", "Sheet: Technical"]


def test_csv_semicolon(tmp_path):
    p = tmp_path / "q.csv"
    p.write_text("Description;Qty;Unit Price\nWidget;2;10,50\n", encoding="utf-8")
    d = extract_document(p)
    assert d.pages[0].tables[0][1] == ["Widget", "2", "10,50"]


def test_layout_tables_grouping():
    txt = "Header text\n  Item   Qty   Price\n\n  Pump   2     $10.00\n\nFooter"
    t = layout_tables(txt)
    assert t and t[0][0] == ["Item", "Qty", "Price"] and t[0][1] == ["Pump", "2", "$10.00"]


def test_unsupported_extension_rejected(tmp_path):
    p = tmp_path / "x.exe"
    p.write_bytes(b"MZ")
    with pytest.raises(ValueError):
        extract_document(p)


# ---------------- upload validation
def test_validate_upload_ok():
    v = validate_upload("quote.pdf", b"%PDF-1.4 ...")
    assert v.ext == ".pdf"


@pytest.mark.parametrize("name,content,msg", [
    ("evil.exe", b"MZ", "unsupported"),
    ("fake.pdf", b"not a pdf", "does not look like"),
    ("empty.pdf", b"", "empty"),
    ("bin.csv", b"a,b\x00\x00", "binary"),
    ("noext", b"abc", "unsupported"),
])
def test_validate_upload_rejects(name, content, msg):
    with pytest.raises(UploadError) as e:
        validate_upload(name, content)
    assert msg in str(e.value)


def test_validate_upload_size_limit():
    with pytest.raises(UploadError):
        validate_upload("big.pdf", b"%PDF" + b"0" * (2 * 1024 * 1024), max_mb=1)


def test_safe_filename_strips_paths():
    assert safe_filename("../../etc/passwd.pdf") == "passwd.pdf"
    assert safe_filename("C:\\x\\a<b>.pdf") == "a_b_.pdf"
