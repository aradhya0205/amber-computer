"""Rule-based supplier quotation extraction.

Produces a structured quote where every value carries evidence
(document, page, snippet). Nothing is invented: a field that cannot be
found is returned as None / status "missing" with a warning.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator, Optional

from ..documents.extract import ExtractedDocument
from .evidence import make_evidence
from .normalize import detect_currency, find_measures, parse_date, parse_money, parse_quantity

INCOTERMS = ["EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DAT", "DDP", "DDU"]
INCOTERM_WORDS = {
    "delivered duty paid": "DDP", "ex works": "EXW", "ex-works": "EXW", "free on board": "FOB",
    "free carrier": "FCA", "delivered at place": "DAP", "cost insurance and freight": "CIF",
    "cost, insurance and freight": "CIF", "carriage paid to": "CPT", "carriage and insurance paid": "CIP",
}
# Terms under which the seller pays main carriage to destination.
FREIGHT_INCLUDED_TERMS = {"DDP", "DAP", "DPU", "DAT", "CPT", "CIP", "CFR", "CIF", "DDU"}
# Terms under which import duty/taxes are also on the seller.
DUTY_INCLUDED_TERMS = {"DDP"}

CHARGE_KEYWORDS = {
    "freight": r"freight|shipping|transport(?:ation)?|carriage|logistics|delivery (?:charges?|costs?|fee)|haulage|crating",
    "tax": r"(?<![a-z])(?:sales tax|vat|gst|hst|taxes|tax|duties|duty)(?![a-z])",
    "installation": r"installation|install(?![a-z])|commissioning|start-?up|erection|site works",
}
INCLUDED_RE = re.compile(r"\b(included|incl\.?|inclusive|no charge|free of charge|n/c|prepaid(?: and| &) allowed|at no (?:additional|extra) cost|ddp)\b", re.I)
EXCLUDED_RE = re.compile(r"\b(excluded|not included|excl\.?|exclusive of|by others|by (?:the )?(?:buyer|purchaser|client|owner|customer)|not in (?:our )?scope|extra|additional charge|to be borne by|for buyer'?s account)\b", re.I)
TBD_RE = re.compile(r"\b(tbd|tbc|to be (?:confirmed|determined|advised|quoted)|quoted separately|upon request|on request|at actuals?|at cost|pending|will advise|estimate to follow)\b", re.I)
TOTAL_RE = re.compile(r"^\s*(?:grand\s+total|total\s+(?:price|amount|quoted|bid|value|cost)|quote\s+total|net\s+total|total)\b(?!\s*(?:price\s*/\s*unit|qty|quantity))", re.I)
SUBTOTAL_RE = re.compile(r"^\s*(?:sub-?\s?total|equipment\s+total|material\s+total|items?\s+total)\b", re.I)
DISCOUNT_RE = re.compile(r"\b(discount|rebate)\b", re.I)

HEADER_SYNONYMS = {
    "desc": ["description", "item description", "item", "product", "equipment", "particulars", "scope", "goods", "material"],
    "model": ["model", "model no", "model number", "part no", "part number", "catalog", "catalogue", "sku", "mfr part", "part #", "p/n"],
    "qty": ["qty", "quantity", "qnty", "no. of units", "nos", "units", "quantity (ea)"],
    "uom": ["uom", "u/m", "unit of measure"],
    "unit_price": ["unit price", "unit rate", "rate", "price/unit", "unit cost", "price each", "each", "price per unit", "unit price (usd)", "unit price (eur)", "price"],
    "total": ["total", "amount", "extended", "extended price", "line total", "ext. price", "ext price", "value", "total price", "net amount"],
}


@dataclass
class Line:
    page: int
    text: str
    source: str  # text | table


def iter_lines(doc: ExtractedDocument) -> Iterator[Line]:
    for p in doc.pages:
        if not p.readable:
            continue
        for ln in (p.text or "").splitlines():
            if ln.strip():
                yield Line(p.page, ln.strip(), "text")
        for t in p.tables:
            for row in t:
                joined = " | ".join(c for c in row if c)
                if joined.strip():
                    yield Line(p.page, joined, "table")


def _field(value, evidence: Optional[dict], confidence: float, warnings: Optional[list] = None) -> dict:
    return {"value": value, "evidence": evidence, "confidence": round(confidence, 3) if value is not None else 0.0,
            "warnings": warnings or []}


def _search(doc: ExtractedDocument, pattern: str, group: int = 1, flags=re.I) -> Optional[tuple[str, Line]]:
    rx = re.compile(pattern, flags)
    for ln in iter_lines(doc):
        m = rx.search(ln.text)
        if m:
            val = m.group(group).strip().lstrip("|: ").strip()
            if val:
                return val, ln
    return None


COMPANY_HINT = re.compile(r"\b(inc|llc|ltd|limited|gmbh|corp|corporation|co\.|company|systems|supply|supplies|power|electric|electrical|industrial|industries|technologies|solutions|group|sa|ag|bv|pvt|plc|engineering|demo)\b", re.I)


def extract_supplier(doc: ExtractedDocument, override: Optional[str] = None) -> dict:
    if override:
        return _field(override, None, 0.95, ["Supplier name entered by user at upload"])
    r = _search(doc, r"(?:supplier|vendor|bidder|seller|company|from|quoted by|submitted by)\s*(?:name)?\s*[:|][\s|:]*(.+)")
    if r:
        name = re.split(r"\s{2,}|\|", r[0])[0].strip(" :")
        if 2 < len(name) < 90:
            return _field(name, make_evidence(doc, r[1].page, r[1].text), 0.9)
    # first company-looking line on page 1
    for ln in iter_lines(doc):
        if ln.page != 1:
            break
        if COMPANY_HINT.search(ln.text) and len(ln.text) < 80 and not re.search(r"quot|date|to:|attn|bill", ln.text, re.I):
            return _field(ln.text.strip(" |"), make_evidence(doc, ln.page, ln.text), 0.6,
                          ["Supplier inferred from letterhead – please verify"])
    return _field(None, None, 0.0, ["Supplier name not found"])


def extract_incoterm(doc: ExtractedDocument) -> dict:
    found: list[tuple[str, Line]] = []
    rx = re.compile(r"\b(" + "|".join(INCOTERMS) + r")\b(?:\s+(?:incoterms?\s*)?(?:20\d\d)?)?")
    for ln in iter_lines(doc):
        low = ln.text.lower()
        for w, code in INCOTERM_WORDS.items():
            if w in low:
                found.append((code, ln))
        for m in rx.finditer(ln.text):
            found.append((m.group(1), ln))
    if not found:
        return _field(None, None, 0.0, ["Delivery terms (Incoterm) not stated"])
    codes = {c for c, _ in found}
    warnings = []
    if len(codes) > 1:
        warnings.append(f"Conflicting delivery terms found: {', '.join(sorted(codes))}")
    code, ln = found[0]
    return _field(code, make_evidence(doc, ln.page, ln.text), 0.9 if len(codes) == 1 else 0.5, warnings)


def _amount_in(text: str, currency: Optional[str]):
    """Return the last money amount in a line (ignoring percentages and qty-like ints)."""
    candidates = []
    for m in re.finditer(r"(?:[$€£₹]|\b(?:USD|EUR|GBP|INR|AUD|CAD|SGD|AED)\b)?\s*\(?-?\d[\d.,'\s]*\d\)?(?:\s*(?:USD|EUR|GBP|INR))?|(?:[$€£])\s*\d", text):
        tok = m.group(0).strip()
        tail = text[m.end():m.end() + 2]
        if tail.strip().startswith("%"):
            continue
        has_cur = bool(re.search(r"[$€£₹]|USD|EUR|GBP|INR|AUD|CAD|SGD|AED", tok))
        money = parse_money(tok, currency)
        if money.amount is None:
            continue
        has_sep = bool(re.search(r"[.,]\d{2}\b|,\d{3}", tok))
        candidates.append((has_cur or has_sep, money, tok))
    strong = [c for c in candidates if c[0]]
    if strong:
        return strong[-1][1]
    return None


def classify_charge_line(text: str, currency: Optional[str]) -> tuple[str, Optional[float], Optional[float]]:
    """Return (status, amount, rate%) for a charge mention."""
    rate = None
    pm = re.search(r"(\d+(?:[.,]\d+)?)\s*%", text)
    if pm:
        rate = float(pm.group(1).replace(",", "."))
    money = _amount_in(text, currency)
    amount = money.amount if money else None
    if EXCLUDED_RE.search(text) and not re.search(r"\bnot\s+excluded\b", text, re.I):
        return "excluded", amount, rate
    if TBD_RE.search(text):
        return "tbd", amount, rate
    if INCLUDED_RE.search(text) or (amount == 0 and money is not None):
        return "included", 0.0 if amount in (None, 0) else amount, rate
    if amount is not None:
        return "quoted", amount, rate
    if rate is not None:
        return "rate_only", None, rate
    return "mentioned", None, None


def _header_map(row: list[str]) -> dict[str, int]:
    """Map header cells to fields, preferring the most specific synonym."""
    norm = [re.sub(r"\s+", " ", (c or "").lower()).strip(" :#") for c in row]
    mapping: dict[str, int] = {}
    used: set[int] = set()
    for key in ["unit_price", "total", "qty", "uom", "model", "desc"]:
        for syn in HEADER_SYNONYMS[key]:
            hit = None
            for idx, c in enumerate(norm):
                if idx in used or not c:
                    continue
                if c == syn or (len(syn) > 3 and c.startswith(syn)):
                    if key == "total" and ("unit" in c or "each" in c):
                        continue
                    if key == "qty" and "price" in c:
                        continue
                    hit = idx
                    break
            if hit is not None:
                mapping[key] = hit
                used.add(hit)
                break
    return mapping


def extract_line_items(doc: ExtractedDocument, currency: Optional[str]) -> tuple[list[dict], list[dict], list[str]]:
    """Return (line_items, charge_rows_from_tables, warnings)."""
    items: list[dict] = []
    charge_rows: list[dict] = []
    warnings: list[str] = []
    for p in doc.pages:
        if not p.readable:
            continue
        for t in p.tables:
            header_idx, hmap = None, {}
            for i, row in enumerate(t[:40]):
                m = _header_map(row)
                if "desc" in m and ("qty" in m or "unit_price" in m or "total" in m):
                    header_idx, hmap = i, m
                    break
            if header_idx is None:
                continue
            for row in t[header_idx + 1:]:
                cells = row + [""] * (max(hmap.values()) + 1 - len(row))
                desc = cells[hmap["desc"]]
                joined = " | ".join(c for c in row if c)
                if not desc and not joined:
                    continue
                label = desc or joined
                if any(re.search(rx, label, re.I) for rx in CHARGE_KEYWORDS.values()) or SUBTOTAL_RE.search(label) \
                        or TOTAL_RE.search(label) or DISCOUNT_RE.search(label):
                    charge_rows.append({"page": p.page, "text": joined})
                    continue
                qty = parse_quantity(cells[hmap["qty"]]) if "qty" in hmap and cells[hmap["qty"]] else None
                up = parse_money(cells[hmap["unit_price"]], currency) if "unit_price" in hmap and cells[hmap["unit_price"]] else None
                tot = parse_money(cells[hmap["total"]], currency) if "total" in hmap and cells[hmap["total"]] else None
                if not desc or (qty is None and up is None and tot is None):
                    continue
                if (up is None or up.amount is None) and (tot is None or tot.amount is None):
                    if re.search(r"\b(tbd|tbc|n/?a|on request)\b", joined, re.I):
                        warnings.append(f"Line item '{desc[:60]}' has no price (marked TBD/N/A)")
                        items.append(_item(doc, p.page, joined, desc, cells, hmap, qty, None, None, ["Price not quoted"]))
                    continue
                item_warn: list[str] = []
                for obj in (qty, up, tot):
                    if obj is not None:
                        item_warn += obj.warnings
                items.append(_item(doc, p.page, joined, desc, cells, hmap, qty, up, tot, item_warn))
    if not items:
        items, w = _text_line_items(doc, currency)
        warnings += w
    if not items:
        warnings.append("No priced line items could be extracted")
    return items, charge_rows, warnings


def _item(doc, page, joined, desc, cells, hmap, qty, up, tot, warns) -> dict:
    q = qty.value if qty else None
    unit_price = up.amount if up else None
    stated_total = tot.amount if tot else None
    computed = round(q * unit_price, 2) if q is not None and unit_price is not None else None
    if unit_price is None and stated_total is not None and q:
        unit_price = round(stated_total / q, 4)
        warns.append("Unit price derived from line total ÷ quantity")
    if q is None:
        warns.append("Quantity missing")
    if computed is not None and stated_total is not None and abs(computed - stated_total) > max(1.0, 0.005 * stated_total):
        warns.append(f"Arithmetic conflict: qty × unit price = {computed:,.2f} but line total states {stated_total:,.2f}")
    return {
        "description": desc,
        "model": cells[hmap["model"]] if "model" in hmap and hmap["model"] < len(cells) else None,
        "quantity": q,
        "unit": qty.unit if qty else "EA",
        "quantity_raw": qty.raw if qty else None,
        "unit_price": unit_price,
        "stated_line_total": stated_total,
        "computed_line_total": computed,
        "line_total": stated_total if stated_total is not None else computed,
        "evidence": make_evidence(doc, page, joined, "table", 0.85),
        "warnings": warns,
    }


TEXT_ITEM_RE = re.compile(
    r"(?P<qty>\b\d+(?:[.,]\d+)?|\b(?:one|two|three|four|five|six|eight|ten|twelve)\b(?:\s*\(\d+\))?)\s*(?:x|×|nos?\.?|units?|ea|pcs|sets?)\s+(?P<desc>.+?)\s+(?:@|at)\s*(?P<price>(?:[$€£]|USD|EUR|GBP)?\s?[\d.,]+(?:\s*(?:USD|EUR|GBP))?)(?:\s*(?:each|ea|/unit|per unit))?",
    re.I)


def _text_line_items(doc: ExtractedDocument, currency: Optional[str]) -> tuple[list[dict], list[str]]:
    items, warnings = [], []
    for ln in iter_lines(doc):
        if ln.source != "text":
            continue
        m = TEXT_ITEM_RE.search(ln.text)
        if not m:
            continue
        qty = parse_quantity(m.group("qty"))
        up = parse_money(m.group("price"), currency)
        if up.amount is None:
            continue
        computed = round(qty.value * up.amount, 2) if qty.value is not None else None
        items.append({
            "description": m.group("desc").strip(" -:"), "model": None, "quantity": qty.value, "unit": qty.unit,
            "quantity_raw": qty.raw, "unit_price": up.amount, "stated_line_total": None,
            "computed_line_total": computed, "line_total": computed,
            "evidence": make_evidence(doc, ln.page, ln.text, "text", 0.7),
            "warnings": qty.warnings + up.warnings + ["Line item parsed from free text – verify"],
        })
    return items, warnings


def extract_charges(doc: ExtractedDocument, currency: Optional[str], table_rows: list[dict]) -> tuple[dict, list[dict], dict, list[str]]:
    """Find freight / tax / installation mentions, exclusions, subtotal/total."""
    mentions: dict[str, list[dict]] = {k: [] for k in CHARGE_KEYWORDS}
    exclusions: list[dict] = []
    totals: dict = {"subtotal": None, "total": None, "discounts": []}
    warnings: list[str] = []
    in_excl = False
    seen = set()
    for ln in iter_lines(doc):
        key = (ln.page, ln.text)
        if key in seen:
            continue
        seen.add(key)
        text = ln.text
        low = text.lower()
        if re.match(r"^\s*(exclusions?|not included|items not included|clarifications? (?:and|&) exclusions?|scope exclusions?)\s*:?\s*$", low):
            in_excl = True
            continue
        if in_excl:
            if re.match(r"^\s*([-•*–]|\d+[.)]|[a-z][.)])\s*", text) and len(text) < 220:
                item = re.sub(r"^\s*([-•*–]|\d+[.)]|[a-z][.)])\s*", "", text)
                exclusions.append({"text": item, "evidence": make_evidence(doc, ln.page, text)})
                for cat, rx in CHARGE_KEYWORDS.items():
                    if re.search(rx, item, re.I):
                        mentions[cat].append({"status": "excluded", "amount": None, "rate": None,
                                              "evidence": make_evidence(doc, ln.page, text), "text": text})
                continue
            in_excl = False
        if re.match(r"^\s*exclusions?\s*:\s*\S", low):
            body = text.split(":", 1)[1]
            for part in re.split(r"[;,]", body):
                if part.strip():
                    exclusions.append({"text": part.strip(), "evidence": make_evidence(doc, ln.page, text)})
                    for cat, rx in CHARGE_KEYWORDS.items():
                        if re.search(rx, part, re.I):
                            mentions[cat].append({"status": "excluded", "amount": None, "rate": None,
                                                  "evidence": make_evidence(doc, ln.page, text), "text": text})
            continue
        if SUBTOTAL_RE.search(text):
            m = _amount_in(text, currency)
            if m and totals["subtotal"] is None:
                totals["subtotal"] = {"value": m.amount, "evidence": make_evidence(doc, ln.page, text)}
            continue
        if TOTAL_RE.search(text) and not re.search(r"line total|total price\s*\|?\s*$", low):
            m = _amount_in(text, currency)
            if m:
                totals["total"] = {"value": m.amount, "evidence": make_evidence(doc, ln.page, text)}
            continue
        if DISCOUNT_RE.search(text):
            m = _amount_in(text, currency)
            if m and m.amount:
                totals["discounts"].append({"value": -abs(m.amount), "evidence": make_evidence(doc, ln.page, text)})
            continue
        for cat, rx in CHARGE_KEYWORDS.items():
            if re.search(rx, text, re.I):
                if cat == "tax" and re.search(r"tax\s*(id|number|no\.?|reg)|gstin|vat\s*(no|reg|id)", low):
                    continue
                if cat == "freight" and re.search(r"lead time|weeks|ARO|delivery date", text, re.I) and not re.search(r"freight|shipping", low):
                    continue
                status, amount, rate = classify_charge_line(text, currency)
                mentions[cat].append({"status": status, "amount": amount, "rate": rate,
                                      "evidence": make_evidence(doc, ln.page, text), "text": text})
    return mentions, exclusions, totals, warnings


def extract_terms(doc: ExtractedDocument, date_pref: str = "dmy") -> dict:
    out = {}
    r = _search(doc, r"(?:quot(?:e|ation)|proposal|offer|bid)\s*(?:no\.?|number|#|ref(?:erence)?|id)[\s:#.|]*([A-Z0-9][A-Z0-9\-/_.]{2,})")
    out["quote_number"] = _field(r[0], make_evidence(doc, r[1].page, r[1].text), 0.9) if r else _field(None, None, 0, ["Quotation number not found"])
    r = _search(doc, r"(?:rfq|rfp|p\.?o\.?|purchase order|enquiry|inquiry|tender)\s*(?:no\.?|number|#|ref(?:erence)?)?[\s:#.|]*([A-Z0-9][A-Z0-9\-/_.]{3,})")
    out["buyer_reference"] = _field(r[0], make_evidence(doc, r[1].page, r[1].text), 0.8) if r else _field(None, None, 0)
    r = _search(doc, r"(?:quot(?:e|ation)\s*date|offer\s*date|proposal\s*date|date\s*of\s*(?:quote|issue)|issue\s*date|(?<![a-z] )(?<![a-z])date)\s*[:|][\s|:]*(.{6,30})")
    if r:
        pd = parse_date(r[0], prefer=date_pref)
        out["quote_date"] = _field(pd.iso, make_evidence(doc, r[1].page, r[1].text), 0.6 if pd.ambiguous else 0.9, pd.warnings)
    else:
        out["quote_date"] = _field(None, None, 0, ["Quotation date not found"])
    r = _search(doc, r"(?:valid(?:ity)?\s*(?:until|till|through|to|for|period)?)\s*[:|]?\s*(.{2,40})")
    if r:
        pd = parse_date(r[0])
        val = pd.iso
        if not val:
            dm = re.search(r"(\d+)\s*days", r[0], re.I)
            val = f"{dm.group(1)} days" if dm else r[0]
        out["validity"] = _field(val, make_evidence(doc, r[1].page, r[1].text), 0.8)
    else:
        out["validity"] = _field(None, None, 0)
    r = _search(doc, r"(?:payment\s*terms?|terms\s*of\s*payment)\s*[:|]?\s*(.{2,80})")
    out["payment_terms"] = _field(r[0], make_evidence(doc, r[1].page, r[1].text), 0.85) if r else _field(None, None, 0, ["Payment terms not stated"])
    r = _search(doc, r"(warrant(?:y|ies)[^\n]{0,120})")
    if r:
        months = None
        for meas in find_measures(r[0]):
            if meas.dimension == "duration":
                months = meas.base_value
                break
        out["warranty"] = _field(r[0], make_evidence(doc, r[1].page, r[1].text), 0.8)
        out["warranty_months"] = months
    else:
        out["warranty"] = _field(None, None, 0, ["Warranty not stated"])
        out["warranty_months"] = None
    r = None
    for pat in (r"((?:lead\s*time|delivery\s*(?:time|period|schedule|date)|ship(?:ment|ping)?\s*date|ready\s*to\s*ship|"
                r"delivered\s*(?:by|within|on))\s*[:|]?\s*[^\n]{2,80})",
                r"(delivery\s*[:|]\s*[^\n]{2,80})"):
        found = _search(doc, pat)
        if found and not re.search(r"freight|charges?|cost|delivery terms", found[0], re.I):
            r = found
            break
    lead = {"text": None, "days": None, "date": None}
    if r:
        lead["text"] = r[0]
        for meas in find_measures(r[0]):
            if meas.dimension == "lead":
                lead["days"] = meas.base_value
        pd = parse_date(r[0])
        if pd.iso:
            lead["date"] = pd.iso
        out["delivery"] = _field(r[0], make_evidence(doc, r[1].page, r[1].text), 0.8)
    else:
        out["delivery"] = _field(None, None, 0, ["Delivery lead time / date not stated"])
    out["delivery_parsed"] = lead
    return out


def parse_quote(doc: ExtractedDocument, supplier_override: Optional[str] = None,
                currency_override: Optional[str] = None, date_pref: str = "dmy") -> dict:
    warnings = list(doc.warnings)
    supplier = extract_supplier(doc, supplier_override)
    r = _search(doc, r"currency\s*[:|]?\s*([A-Z]{3})\b")
    currency = currency_override or (r[0].upper() if r else None) or detect_currency(doc.text)
    if not currency:
        warnings.append("Quote currency could not be determined")
    incoterm = extract_incoterm(doc)
    items, charge_rows, w = extract_line_items(doc, currency)
    warnings += w
    mentions, exclusions, totals, w2 = extract_charges(doc, currency, charge_rows)
    warnings += w2
    terms = extract_terms(doc, date_pref)
    for key, val in terms.items():
        if isinstance(val, dict):
            for w in val.get("warnings", []):
                if "ambiguous" in w.lower():
                    warnings.append(f"{key.replace('_', ' ').capitalize()}: {w}")
    unreadable = [p.page for p in doc.pages if not p.readable]
    if unreadable:
        warnings.append(f"Unreadable pages: {unreadable} – values on these pages cannot be verified")
    return {
        "document": doc.name,
        "supplier": supplier,
        "currency": currency,
        "currency_evidence": make_evidence(doc, r[1].page, r[1].text) if r else None,
        "incoterm": incoterm,
        "line_items": items,
        "charge_mentions": mentions,
        "exclusions": exclusions,
        "stated_totals": totals,
        "terms": terms,
        "unreadable_pages": unreadable,
        "ocr_used": doc.ocr_used,
        "warnings": warnings,
    }
