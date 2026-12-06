"""Document intelligence: text + table extraction with page references.

Supported: PDF (pdfplumber; OCR via Tesseract when installed), DOCX,
XLSX, CSV and TXT. Every page keeps its 1-based page number so that all
downstream evidence can cite `document name + page`.
"""
from __future__ import annotations

import csv
import io
import logging
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from ..config import settings

log = logging.getLogger("amber.extract")


@dataclass
class Page:
    page: int
    text: str
    tables: list[list[list[str]]] = field(default_factory=list)
    method: str = "text"          # text | ocr | sheet | csv | docx
    readable: bool = True
    page_label: str = ""          # e.g. "Sheet: Quote" for spreadsheets

    def full_text(self) -> str:
        """Page text plus table rows rendered as pipe-separated lines."""
        parts = [self.text]
        for t in self.tables:
            for row in t:
                parts.append(" | ".join(c for c in row if c))
        return "\n".join(p for p in parts if p)


@dataclass
class ExtractedDocument:
    name: str
    kind: str
    pages: list[Page]
    warnings: list[str] = field(default_factory=list)
    ocr_used: bool = False
    page_reference_mode: str = "physical"  # physical | sheet | approximate

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "ExtractedDocument":
        pages = [Page(**p) for p in d.get("pages", [])]
        return ExtractedDocument(d["name"], d["kind"], pages, d.get("warnings", []), d.get("ocr_used", False),
                                 d.get("page_reference_mode", "physical"))

    def page(self, n: int) -> Optional[Page]:
        for p in self.pages:
            if p.page == n:
                return p
        return None

    @property
    def text(self) -> str:
        return "\n".join(p.full_text() for p in self.pages)


def _clean_cell(c) -> str:
    if c is None:
        return ""
    return re.sub(r"\s+", " ", str(c)).strip()


def ocr_available() -> bool:
    if not settings.ocr_enabled:
        return False
    try:
        import pytesseract  # noqa: F401
    except Exception:
        return False
    return shutil.which("tesseract") is not None


def _ocr_pdf_page(path: Path, index: int) -> str:
    import pypdfium2 as pdfium
    import pytesseract

    pdf = pdfium.PdfDocument(str(path))
    try:
        img = pdf[index].render(scale=300 / 72).to_pil()
        return pytesseract.image_to_string(img)
    finally:
        pdf.close()


def _cells_with_offsets(line: str) -> list[tuple[int, str]]:
    return [(m.start(), _clean_cell(m.group(0))) for m in re.finditer(r"\S+(?: \S+)*", line)]


def _align_block(lines: list[str]) -> list[list[str]]:
    """Align cells of a layout block into columns using character offsets.

    The row with the most cells defines the column starts; every other row's
    cells are placed in the column whose start is closest, so empty cells
    stay empty instead of shifting values left.
    """
    rows = [_cells_with_offsets(ln) for ln in lines]
    ref = max(rows, key=len)
    starts = [off for off, _ in ref]
    out = []
    for row in rows:
        cells = [""] * len(starts)
        for off, txt in row:
            # right-aligned numbers end near the column end: use nearest start by midpoint
            mid = off + len(txt) / 2
            ref_mids = [st + len(ref[i][1]) / 2 for i, st in enumerate(starts)]
            idx = min(range(len(starts)), key=lambda i: min(abs(off - starts[i]), abs(mid - ref_mids[i])))
            cells[idx] = (cells[idx] + " " + txt).strip() if cells[idx] else txt
        out.append(cells)
    return out


def layout_tables(layout_text: str) -> list[list[list[str]]]:
    """Reconstruct tables from layout-preserving text.

    Consecutive lines that split into >= 3 cells on runs of 2+ spaces are
    grouped into one block and column-aligned. Works well for generated
    quotations; complex layouts should be reviewed by the user.
    """
    tables: list[list[list[str]]] = []
    block: list[str] = []
    for raw in layout_text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue  # layout mode inserts blank lines between table rows
        n = len([c for c in re.split(r"\s{2,}", line.strip()) if c.strip()])
        if n >= 3 or (n == 2 and block):
            block.append(line)
        else:
            if len(block) >= 2:
                tables.append(_align_block(block))
            block = []
    if len(block) >= 2:
        tables.append(_align_block(block))
    return tables


def extract_pdf(path: Path, name: str) -> ExtractedDocument:
    """Text via PDFium (pypdfium2); tables via pypdf layout-mode text."""
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    pages: list[Page] = []
    warnings: list[str] = []
    ocr_used = False
    can_ocr = ocr_available()
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        raise ValueError("PDF is encrypted/password-protected")
    pdf = pdfium.PdfDocument(str(path))
    try:
        n_pages = len(pdf)
        for i in range(n_pages):
            tp = pdf[i].get_textpage()
            text = (tp.get_text_range() or "").replace("\r\n", "\n").replace("\r", "\n")
            tp.close()
            tables: list[list[list[str]]] = []
            try:
                layout = reader.pages[i].extract_text(extraction_mode="layout") or ""
                tables = layout_tables(layout)
            except Exception as exc:  # pragma: no cover - layout edge cases
                warnings.append(f"Page {i + 1}: table reconstruction failed ({exc})")
            page = Page(page=i + 1, text=text, tables=tables)
            if len(text.strip()) < settings.min_text_chars_per_page:
                if can_ocr:
                    try:
                        page.text = _ocr_pdf_page(path, i)
                        page.method = "ocr"
                        ocr_used = True
                        warnings.append(f"Page {i + 1}: scanned page – text recovered by OCR (verify values)")
                    except Exception as exc:
                        page.readable = False
                        warnings.append(f"Page {i + 1}: OCR failed ({exc})")
                else:
                    page.readable = False
                    warnings.append(
                        f"Page {i + 1}: little or no extractable text (scanned image?). "
                        "OCR unavailable – install Tesseract to read scanned pages. Treat as UNREADABLE.")
            pages.append(page)
    finally:
        pdf.close()
    return ExtractedDocument(name, "pdf", pages, warnings, ocr_used)


def extract_docx(path: Path, name: str) -> ExtractedDocument:
    import docx
    from docx.oxml.ns import qn

    d = docx.Document(str(path))
    pages: list[Page] = [Page(page=1, text="", method="docx")]
    buf: list[str] = []
    body = d.element.body
    table_iter = iter(d.tables)
    for child in body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            text = "".join(t.text or "" for t in child.iter(qn("w:t")))
            breaks = [b for b in child.iter(qn("w:br")) if b.get(qn("w:type")) == "page"]
            if text.strip():
                buf.append(text)
            if breaks:
                pages[-1].text = "\n".join(buf)
                buf = []
                pages.append(Page(page=len(pages) + 1, text="", method="docx"))
        elif tag == "tbl":
            try:
                t = next(table_iter)
            except StopIteration:
                continue
            rows = []
            for r in t.rows:
                cells = []
                seen = set()
                for c in r.cells:
                    if id(c._tc) in seen:  # merged cells repeat
                        continue
                    seen.add(id(c._tc))
                    cells.append(_clean_cell(c.text))
                rows.append(cells)
            pages[-1].tables.append(rows)
    pages[-1].text = "\n".join(buf)
    warnings = []
    mode = "approximate"
    if len(pages) == 1:
        warnings.append("DOCX has no explicit page breaks – all content referenced as page 1 (approximate).")
    return ExtractedDocument(name, "docx", pages, warnings, False, mode)


def extract_xlsx(path: Path, name: str) -> ExtractedDocument:
    import openpyxl

    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    pages: list[Page] = []
    warnings: list[str] = []
    for i, ws in enumerate(wb.worksheets):
        rows = []
        for row in ws.iter_rows(values_only=True):
            cells = [_clean_cell(c) for c in row]
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                rows.append(cells)
        text = "\n".join(" | ".join(c for c in r if c) for r in rows)
        pages.append(Page(page=i + 1, text="", tables=[rows] if rows else [], method="sheet",
                          page_label=f"Sheet: {ws.title}"))
        if not rows:
            warnings.append(f"Sheet '{ws.title}' is empty")
        _ = text
    wb.close()
    return ExtractedDocument(name, "xlsx", pages, warnings, False, "sheet")


def extract_csv(path: Path, name: str) -> ExtractedDocument:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            content = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(content[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [[_clean_cell(c) for c in r] for r in csv.reader(io.StringIO(content), dialect) if any(r)]
    return ExtractedDocument(name, "csv", [Page(page=1, text="", tables=[rows], method="csv", page_label="Sheet: CSV")],
                             [], False, "sheet")


def extract_txt(path: Path, name: str) -> ExtractedDocument:
    content = path.read_text(encoding="utf-8", errors="replace")
    chunks = content.split("\f")
    pages = [Page(page=i + 1, text=c) for i, c in enumerate(chunks)]
    return ExtractedDocument(name, "txt", pages, [], False)


EXTRACTORS = {
    ".pdf": extract_pdf, ".docx": extract_docx, ".xlsx": extract_xlsx, ".xlsm": extract_xlsx,
    ".csv": extract_csv, ".txt": extract_txt,
}


def extract_document(path: Path, name: Optional[str] = None) -> ExtractedDocument:
    path = Path(path)
    name = name or path.name
    ext = path.suffix.lower()
    fn = EXTRACTORS.get(ext)
    if not fn:
        raise ValueError(f"Unsupported file type: {ext}")
    try:
        doc = fn(path, name)
    except Exception as exc:
        log.exception("Extraction failed for %s", name)
        raise ValueError(f"Could not read '{name}': {exc}") from exc
    if not any(p.full_text().strip() for p in doc.pages):
        doc.warnings.append("No readable text found in document.")
    return doc
