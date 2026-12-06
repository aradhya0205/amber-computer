"""AGENT 2 – Specification Compliance Agent.

Checks every supplier against every requirement and classifies each pair
as COMPLIANT, NON_COMPLIANT or UNKNOWN, with evidence (document + page +
snippet) and a plain-language reason.

Safety rules: missing evidence is UNKNOWN (never compliant); conflicting
values are UNKNOWN pending clarification; units are normalised before
comparison and incompatible units (e.g. kW vs kVA) are not guessed.
"""
from __future__ import annotations

import re
from typing import Optional

from ..documents.extract import ExtractedDocument
from ..parsing.evidence import make_evidence
from ..parsing.normalize import find_measures, norm_text, to_base
from ..parsing.quote_parser import iter_lines
from ..parsing.spec_parser import load_terms

AGENT_NAME = "spec_compliance"
AGENT_VERSION = "1.0"

COMPLIANT, NON_COMPLIANT, UNKNOWN = "COMPLIANT", "NON_COMPLIANT", "UNKNOWN"
RELATED_DIMS = {frozenset({"power", "apparent_power"}): "kW and kVA cannot be compared without a stated power factor"}


def _neg_near(text: str, start: int, end: int) -> Optional[str]:
    """Look for negation or pending wording near a match (same line)."""
    terms = load_terms()
    window = norm_text(text[max(0, start - 40): end + 40])
    after = norm_text(text[end: end + 40])
    for w in terms["pending_words"]:
        if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", window):
            return "pending"
    if re.search(r"^\s*[^a-z0-9]*\s*(listed|certified|compliant|approved)?\s*[:|\-]?\s*(no|n|x|✗|false)\b", after):
        return "negated"
    near = norm_text(text[max(0, start - 30): end + 25])
    for w in ("not", "non", "without", "isn't", "cannot"):
        if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", near):
            return "negated"
    return None


def _cert_regex(value: str) -> re.Pattern:
    code, number = value.split(" ", 1)
    code_rx = r"c?UL(?:us)?" if code == "UL" else re.escape(code)
    num_rx = re.escape(number).replace(r"\-", r"[-\s.]?")
    return re.compile(rf"\b{code_rx}\s*(?:std\.?|standard|listed to|certified to)?\s*[-–]?\s*{num_rx}(?![0-9])", re.I)


def check_certification(req: dict, docs: list[ExtractedDocument]) -> dict:
    rx = _cert_regex(req["value"])
    hits = []
    other_standards = set()
    for d in docs:
        for ln in iter_lines(d):
            m = rx.search(ln.text)
            if m:
                hits.append((d, ln, _neg_near(ln.text, m.start(), m.end())))
            elif re.search(r"\b(UL|IEC|EN|CSA)\s*\d{2,5}", ln.text) and len(other_standards) < 5:
                for om in re.finditer(r"\b(?:UL|IEC|EN|CSA)\s*[-]?\s*\d{2,5}(?:-\d+)*", ln.text):
                    other_standards.add(om.group(0))
    if not hits:
        reason = f"No mention of {req['value']} in the supplier's documents."
        if other_standards:
            reason += f" Supplier cites {', '.join(sorted(other_standards))}, which is not treated as equivalent."
        return _res(UNKNOWN, None, None, reason, 0.0)
    negs = [h for h in hits if h[2] == "negated"]
    pend = [h for h in hits if h[2] == "pending"]
    pos = [h for h in hits if h[2] is None]
    if negs and pos:
        d, ln, _ = negs[0]
        return _res(UNKNOWN, "conflicting statements", make_evidence(d, ln.page, ln.text),
                    f"Conflicting statements about {req['value']} (both affirmed and negated) – clarification needed.", 0.4,
                    extra=[make_evidence(h[0], h[1].page, h[1].text) for h in pos[:2]])
    if negs:
        d, ln, _ = negs[0]
        return _res(NON_COMPLIANT, "not certified", make_evidence(d, ln.page, ln.text),
                    f"Supplier document states the product is NOT {req['value']} listed/compliant.", 0.85)
    if pend and not pos:
        d, ln, _ = pend[0]
        return _res(UNKNOWN, "certification pending", make_evidence(d, ln.page, ln.text),
                    f"{req['value']} certification is stated as pending/in progress – not verified.", 0.6)
    d, ln, _ = pos[0]
    strong = bool(re.search(r"listed|certified|compliant|approved|conform|tested|yes|✓", ln.text, re.I))
    return _res(COMPLIANT, req["value"], make_evidence(d, ln.page, ln.text),
                f"Supplier document explicitly references {req['value']}{' as listed/certified' if strong else ''}.",
                0.9 if strong else 0.7)


def _compare(op: str, val: float, req: dict) -> bool:
    tgt = req["base_value"]
    if op == ">=":
        return val >= tgt - 1e-9
    if op == "<=":
        return val <= tgt + 1e-9
    if op == "range":
        return req["base_value"] - 1e-9 <= val <= req["base_value_max"] + 1e-9
    return abs(val - tgt) <= max(1e-9, 0.01 * abs(tgt))


def _fmt_req(req: dict) -> str:
    sym = {">=": "≥", "<=": "≤", "=": "=", "range": "between"}.get(req["operator"], req["operator"])
    if req["operator"] == "range":
        return f"between {req['value']:g} and {req['value_max']:g} {req['unit']}"
    return f"{sym} {req['value']:g} {req['unit']}"


def check_numeric(req: dict, docs: list[ExtractedDocument]) -> dict:
    aliases = [a.lower() for a in (req.get("keywords") or [])]
    if not aliases and req.get("label"):
        aliases = [req["label"].lower()]
    candidates = []   # (alias_rank, doc, line, measure, is_range_pair)
    related = []
    for d in docs:
        for ln in iter_lines(d):
            t = norm_text(ln.text)
            rank = None
            pos = -1
            for i, a in enumerate(aliases):
                mm = re.search(rf"(?<![a-z]){re.escape(a)}(?![a-z])", t)
                if mm:
                    rank, pos = i, mm.end()
                    break
            if rank is None:
                continue
            # measures appearing after the keyword (fall back to whole line)
            seg = ln.text
            measures = find_measures(seg)
            same = [m for m in measures if m.dimension == req["dimension"]]
            if same:
                rng = re.search(r"(\d[\d,.]*)\s*(?:-|–|to)\s*(\d[\d,.]*)\s*" + re.escape(same[0].unit), seg, re.I)
                candidates.append((rank, d, ln, same, bool(rng)))
            else:
                for m in measures:
                    if frozenset({m.dimension, req["dimension"]}) in RELATED_DIMS:
                        related.append((rank, d, ln, m))
    if not candidates:
        if related:
            rank, d, ln, m = sorted(related, key=lambda x: x[0])[0]
            note = RELATED_DIMS[frozenset({m.dimension, req['dimension']})]
            return _res(UNKNOWN, m.raw, make_evidence(d, ln.page, ln.text),
                        f"Supplier states {m.raw}, but the requirement is {_fmt_req(req)}; {note}.", 0.5)
        return _res(UNKNOWN, None, None, f"No value found for {req['label']} in the supplier's documents "
                                         f"(requirement {_fmt_req(req)}). Missing evidence is not treated as compliance.", 0.0)
    best_rank = min(c[0] for c in candidates)
    best = [c for c in candidates if c[0] == best_rank]
    verdicts = []
    for rank, d, ln, ms, is_range in best:
        if is_range and req["operator"] in ("=", "range"):
            rng = re.search(r"(\d[\d,.]*)\s*(?:-|–|to)\s*(\d[\d,.]*)\s*" + re.escape(ms[0].unit), ln.text, re.I)
            a = to_base(float(rng.group(1).replace(",", "")), ms[0].unit)
            b = to_base(float(rng.group(2).replace(",", "")), ms[0].unit)
            lo, hi = sorted([a.base_value, b.base_value])
            if req["operator"] == "range":
                ok = lo >= req["base_value"] - 1e-9 and hi <= req["base_value_max"] + 1e-9
            else:
                ok = lo - 1e-9 <= req["base_value"] <= hi + 1e-9
            verdicts.append((ok, f"{rng.group(1)}–{rng.group(2)} {ms[0].unit}", d, ln, f"range {lo:g}–{hi:g} {ms[0].base_unit}"))
            continue
        m = ms[0]
        ok = _compare(req["operator"], m.base_value, req)
        verdicts.append((ok, m.raw, d, ln, f"{m.base_value:g} {m.base_unit}"))
    vals = {v[4] for v in verdicts}
    oks = {v[0] for v in verdicts}
    ok, raw, d, ln, normv = verdicts[0]
    ev = make_evidence(d, ln.page, ln.text)
    marketing = bool(re.search(r"\bup to\b", ln.text, re.I)) and req["operator"] == ">="
    if len(oks) > 1:
        return _res(UNKNOWN, ", ".join(sorted({v[1] for v in verdicts})), ev,
                    f"Conflicting values for {req['label']} in supplier documents ({', '.join(sorted(vals))}) – "
                    f"some meet and some fail {_fmt_req(req)}. Clarification required.", 0.35,
                    extra=[make_evidence(v[2], v[3].page, v[3].text) for v in verdicts[1:3]])
    conf = 0.9 if best_rank <= 2 else 0.75
    if len(vals) > 1:
        conf -= 0.1
    if ok:
        reason = f"Supplier states {raw} ({normv}), which meets the requirement {_fmt_req(req)}."
        if marketing:
            reason += " Note: stated as 'up to' (maximum) – verify at the specified operating point."
            conf -= 0.25
        return _res(COMPLIANT, raw, ev, reason, conf)
    return _res(NON_COMPLIANT, raw, ev, f"Supplier states {raw} ({normv}), which does NOT meet the requirement "
                                        f"{_fmt_req(req)}.", conf)


def _synonyms(value: str) -> list[str]:
    v = norm_text(value)
    for canon, syns in load_terms()["value_synonyms"].items():
        if v == canon or v in syns:
            return syns
    return [v]


def check_text(req: dict, docs: list[ExtractedDocument]) -> dict:
    wanted = _synonyms(req["value"])
    all_groups = load_terms()["value_synonyms"]
    keywords = [k.lower() for k in (req.get("keywords") or [])]
    keyword_lines = []
    for d in docs:
        for ln in iter_lines(d):
            t = norm_text(ln.text)
            for w in wanted:
                m = re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", t)
                if m:
                    if _neg_near(t, m.start(), m.end()) == "negated":
                        return _res(NON_COMPLIANT, "negated", make_evidence(d, ln.page, ln.text),
                                    f"Supplier document indicates '{req['value']}' is not provided.", 0.75)
                    return _res(COMPLIANT, w, make_evidence(d, ln.page, ln.text),
                                f"Supplier document states '{w}', matching required '{req['value']}'.", 0.85)
            if any(re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", t) for k in keywords):
                keyword_lines.append((d, ln, t))
    # keyword found with a *different* known value -> non-compliant
    for d, ln, t in keyword_lines:
        for canon, syns in all_groups.items():
            if syns is wanted or canon in wanted:
                continue
            for s in syns:
                if re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", t):
                    return _res(NON_COMPLIANT, s, make_evidence(d, ln.page, ln.text),
                                f"Supplier offers '{s}' for {req['label']}, but '{req['value']}' is required.", 0.8)
    if keyword_lines:
        d, ln, _ = keyword_lines[0]
        return _res(UNKNOWN, None, make_evidence(d, ln.page, ln.text),
                    f"{req['label']} is mentioned but '{req['value']}' could not be confirmed.", 0.3)
    return _res(UNKNOWN, None, None, f"No evidence for {req['label']} = '{req['value']}' in supplier documents.", 0.0)


def check_quantity(req: dict, quote: Optional[dict]) -> dict:
    if not quote or not quote.get("line_items"):
        return _res(UNKNOWN, None, None, "No line items available to verify quantity.", 0.0)
    main = max(quote["line_items"], key=lambda it: (it.get("line_total") or 0))
    q = main.get("quantity")
    if q is None:
        return _res(UNKNOWN, None, main["evidence"], "Quantity not stated for the main line item.", 0.2)
    if req["value"] is not None and abs(q - req["value"]) < 1e-9:
        return _res(COMPLIANT, f"{q:g}", main["evidence"], f"Quoted quantity {q:g} matches required {req['value']:g}.", 0.85)
    return _res(NON_COMPLIANT, f"{q:g}", main["evidence"],
                f"Quoted quantity {q:g} differs from required {req['value']:g} (commercial comparison normalises it).", 0.8)


def _res(status, found, evidence, reason, confidence, extra=None) -> dict:
    return {"status": status, "found_value": found, "evidence": evidence, "additional_evidence": extra or [],
            "reason": reason, "confidence": round(max(0.0, min(0.95, confidence)), 2)}


def evaluate_supplier(reqs: list[dict], docs: list[ExtractedDocument], quote: Optional[dict] = None) -> list[dict]:
    rows = []
    for r in reqs:
        t = r.get("type")
        if t == "certification":
            res = check_certification(r, docs)
        elif t == "numeric" and r.get("base_value") is not None:
            res = check_numeric(r, docs)
        elif t == "text" and r.get("value"):
            res = check_text(r, docs)
        elif t == "quantity":
            res = check_quantity(r, quote)
        else:
            res = _res(UNKNOWN, None, None, "Requirement could not be converted into an automatic check – "
                                            "manual verification required.", 0.0)
        res.update(requirement_id=r["id"], requirement=r["text"], label=r.get("label"), critical=r["critical"])
        rows.append(res)
    return rows


def run(requirements: list[dict], supplier_docs: dict[str, list[ExtractedDocument]],
        quotes_by_supplier: Optional[dict[str, dict]] = None) -> dict:
    quotes_by_supplier = quotes_by_supplier or {}
    suppliers = []
    for name, docs in supplier_docs.items():
        rows = evaluate_supplier(requirements, docs, quotes_by_supplier.get(name))
        crit_nc = [r for r in rows if r["critical"] and r["status"] == NON_COMPLIANT]
        crit_unk = [r for r in rows if r["critical"] and r["status"] == UNKNOWN]
        nc = [r for r in rows if r["status"] == NON_COMPLIANT]
        verified = [r for r in rows if r["status"] != UNKNOWN]
        if crit_nc:
            overall = "NON_COMPLIANT_CRITICAL"
        elif crit_unk:
            overall = "UNVERIFIED_CRITICAL"
        elif nc:
            overall = "NON_COMPLIANT_MINOR"
        elif len(verified) < len(rows):
            overall = "COMPLIANT_WITH_UNKNOWNS"
        else:
            overall = "COMPLIANT"
        conf = (sum(r["confidence"] for r in rows) / len(rows)) if rows else 0.0
        suppliers.append({
            "supplier": name,
            "documents": [d.name for d in docs],
            "results": rows,
            "summary": {
                "total": len(rows),
                "compliant": sum(r["status"] == COMPLIANT for r in rows),
                "non_compliant": len(nc),
                "unknown": sum(r["status"] == UNKNOWN for r in rows),
                "critical_non_compliant": [r["requirement_id"] for r in crit_nc],
                "critical_unknown": [r["requirement_id"] for r in crit_unk],
            },
            "overall": overall,
            "confidence": round(conf, 2),
        })
    return {"agent": AGENT_NAME, "version": AGENT_VERSION, "requirements": requirements, "suppliers": suppliers,
            "notes": ["Missing evidence is classified UNKNOWN, never COMPLIANT.",
                      "Values are unit-normalised before comparison; kW vs kVA is not converted without a power factor."]}
