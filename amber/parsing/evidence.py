"""Evidence records and verification against source documents."""
from __future__ import annotations

from typing import Optional

from ..documents.extract import ExtractedDocument
from .normalize import norm_text


def make_evidence(doc: ExtractedDocument, page: int, snippet: str, method: str = "text",
                  confidence: float = 0.8) -> dict:
    p = doc.page(page)
    return {
        "doc": doc.name,
        "page": page,
        "page_label": (p.page_label if p and p.page_label else f"Page {page}"),
        "page_reference_mode": doc.page_reference_mode,
        "snippet": snippet.strip()[:400],
        "method": (p.method if p and p.method == "ocr" else method),
        "confidence": round(confidence * (0.75 if p and p.method == "ocr" else 1.0), 3),
    }


def verify_evidence(ev: dict, docs: dict[str, ExtractedDocument]) -> tuple[bool, str]:
    """Confirm the snippet really appears on the cited page of the cited document.

    Returns (ok, reason). Used by the Conductor before presenting results, so
    that a wrong page reference or fabricated quote is caught.
    """
    if not ev:
        return False, "No evidence supplied"
    doc = docs.get(ev.get("doc", ""))
    if doc is None:
        return False, f"Document '{ev.get('doc')}' not found"
    page = doc.page(int(ev.get("page") or 0))
    if page is None:
        return False, f"Page {ev.get('page')} does not exist in '{doc.name}'"
    snippet = norm_text(ev.get("snippet", ""))
    if not snippet:
        return False, "Empty snippet"
    hay = norm_text(page.full_text())
    if snippet in hay:
        return True, "Snippet found on cited page"
    # tolerate table-cell joins: compare without separators
    strip = lambda s: "".join(ch for ch in s if ch.isalnum())  # noqa: E731
    if strip(snippet) and strip(snippet) in strip(hay):
        return True, "Snippet found on cited page (whitespace/format-insensitive)"
    # is it on a different page?
    for other in doc.pages:
        if other.page != page.page and strip(snippet) in strip(norm_text(other.full_text())):
            return False, f"Snippet found on page {other.page}, not cited page {page.page}"
    return False, "Snippet not found in cited document"


def first_evidence(evs: list[dict]) -> Optional[dict]:
    return evs[0] if evs else None
