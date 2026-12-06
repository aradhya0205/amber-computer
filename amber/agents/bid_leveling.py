"""AGENT 1 – Bid Leveling Agent.

Turns parsed supplier quotations into comparable totals.

Safety rules enforced here:
* a missing cost is never treated as zero – the bid is marked INCOMPLETE
  and only a *known-cost floor* is reported;
* DDP / delivered terms mark freight as included – nothing is added on top
  (no double counting); a separate freight line under DDP is flagged;
* original currency is preserved; conversion only with a user-supplied rate;
* every number carries a calculation breakdown and evidence.
"""
from __future__ import annotations

import re
from typing import Optional

from ..parsing.quote_parser import DUTY_INCLUDED_TERMS, FREIGHT_INCLUDED_TERMS

AGENT_NAME = "bid_leveling"
AGENT_VERSION = "1.0"


def _tokens(s: str) -> set[str]:
    stop = {"the", "and", "with", "for", "of", "a", "an", "to", "in", "unit", "units", "system", "supply", "ea"}
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in stop and len(w) > 1}


def _similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def _dedupe_mentions(mentions: list[dict]) -> list[dict]:
    out, seen = [], set()
    for m in mentions:
        key = (m["status"], m.get("amount"), m.get("rate"), m["evidence"]["page"] if m.get("evidence") else None)
        if key not in seen:
            seen.add(key)
            out.append(m)
    return out


def resolve_freight(quote: dict) -> dict:
    inc = quote["incoterm"]["value"]
    ms = _dedupe_mentions(quote["charge_mentions"].get("freight", []))
    quoted = [m for m in ms if m["status"] == "quoted" and m["amount"]]
    included = [m for m in ms if m["status"] == "included"]
    excluded = [m for m in ms if m["status"] == "excluded"]
    tbd = [m for m in ms if m["status"] == "tbd"]
    res = {"category": "freight", "status": "missing", "amount": None, "basis": "", "evidence": [], "warnings": []}
    if quoted:
        amounts = sorted({m["amount"] for m in quoted})
        res.update(status="quoted", amount=amounts[-1], basis="Freight charge stated in quotation",
                   evidence=[m["evidence"] for m in quoted])
        if len(amounts) > 1:
            res["warnings"].append(f"Conflicting freight amounts {amounts}; highest used pending clarification")
        if inc in FREIGHT_INCLUDED_TERMS:
            res["warnings"].append(f"Delivery terms are {inc} (freight normally included) but a separate freight "
                                   f"charge is listed – counted once as stated; confirm it is not double-billed")
        if included:
            res["warnings"].append("Quotation states freight both as included and as a separate charge – clarify")
        return res
    if inc in FREIGHT_INCLUDED_TERMS:
        res.update(status="included", amount=0.0, basis=f"{inc} delivery terms – freight included in prices (not added again)",
                   evidence=[quote["incoterm"]["evidence"]] + [m["evidence"] for m in included])
        if excluded:
            res["warnings"].append(f"{inc} terms but an exclusion mentions freight/transport – clarify scope")
        return res
    if included:
        res.update(status="included", amount=0.0, basis="Quotation states freight is included",
                   evidence=[m["evidence"] for m in included])
        return res
    if excluded:
        res.update(status="excluded", basis="Freight excluded / by buyer – cost not priced", evidence=[m["evidence"] for m in excluded])
    elif tbd:
        res.update(status="tbd", basis="Freight marked TBD / to be advised", evidence=[m["evidence"] for m in tbd])
    else:
        res.update(status="missing", basis=f"No freight charge found{' and delivery terms are ' + inc if inc else ''}")
    return res


def resolve_tax(quote: dict, include_tax: bool, taxable_base: float) -> dict:
    inc = quote["incoterm"]["value"]
    ms = _dedupe_mentions(quote["charge_mentions"].get("tax", []))
    res = {"category": "tax", "status": "missing", "amount": None, "rate": None, "basis": "", "evidence": [], "warnings": []}
    quoted = [m for m in ms if m["status"] == "quoted" and m["amount"]]
    rated = [m for m in ms if m.get("rate") is not None and m["status"] in ("rate_only", "quoted", "mentioned")]
    included = [m for m in ms if m["status"] == "included"]
    excluded = [m for m in ms if m["status"] == "excluded"]
    tbd = [m for m in ms if m["status"] == "tbd"]
    if not include_tax:
        res.update(status="not_compared", amount=0.0,
                   basis="Taxes excluded from comparison for all suppliers (project setting)",
                   evidence=[m["evidence"] for m in ms])
        return res
    if quoted:
        amt = quoted[-1]["amount"]
        res.update(status="quoted", amount=amt, rate=quoted[-1].get("rate"), basis="Tax amount stated in quotation",
                   evidence=[m["evidence"] for m in quoted])
        if rated and rated[-1].get("rate") and taxable_base:
            expect = taxable_base * rated[-1]["rate"] / 100
            if abs(expect - amt) > max(1.0, 0.02 * amt):
                res["warnings"].append(f"Stated tax {amt:,.2f} differs from {rated[-1]['rate']}% of taxable base "
                                       f"({expect:,.2f}) – tax base may differ; verify")
        return res
    if rated:
        rate = rated[-1]["rate"]
        res.update(status="computed", rate=rate, amount=round(taxable_base * rate / 100, 2),
                   basis=f"{rate}% stated rate × taxable base {taxable_base:,.2f} (computed by AMBER)",
                   evidence=[m["evidence"] for m in rated])
        return res
    if included:
        res.update(status="included", amount=0.0, basis="Quotation states taxes are included",
                   evidence=[m["evidence"] for m in included])
        if not any(re.search(r"(tax|taxes|vat|gst|hst)", m["text"], re.I) for m in included):
            res["basis"] = "Duties included (DDP / duty-paid wording) – no explicit tax statement"
            res["warnings"].append("Only duty-paid wording found; confirm whether local sales/use tax applies")
        return res
    if inc in DUTY_INCLUDED_TERMS and not excluded:
        res.update(status="included", amount=0.0, basis="DDP – import duties/taxes borne by supplier",
                   evidence=[quote["incoterm"]["evidence"]])
        res["warnings"].append("DDP covers import duties/taxes; confirm whether local sales/use tax applies")
        return res
    if excluded:
        res.update(status="excluded", basis="Taxes excluded – amount not stated", evidence=[m["evidence"] for m in excluded])
    elif tbd:
        res.update(status="tbd", basis="Taxes TBD", evidence=[m["evidence"] for m in tbd])
    else:
        res.update(basis="No tax information found in quotation")
    return res


def resolve_installation(quote: dict, required: bool) -> dict:
    ms = _dedupe_mentions(quote["charge_mentions"].get("installation", []))
    res = {"category": "installation", "status": "missing", "amount": None, "basis": "", "evidence": [], "warnings": []}
    quoted = [m for m in ms if m["status"] == "quoted" and m["amount"]]
    included = [m for m in ms if m["status"] == "included"]
    excluded = [m for m in ms if m["status"] == "excluded"]
    tbd = [m for m in ms if m["status"] == "tbd"]
    if quoted:
        amt = sum(sorted({m["amount"] for m in quoted}))
        res.update(status="quoted", amount=amt, basis="Installation/commissioning charge stated",
                   evidence=[m["evidence"] for m in quoted])
        if len({m["amount"] for m in quoted}) > 1:
            res["warnings"].append("Multiple installation/commissioning amounts summed – verify they are distinct services")
    elif included:
        res.update(status="included", amount=0.0, basis="Installation stated as included", evidence=[m["evidence"] for m in included])
    elif excluded:
        res.update(status="excluded", basis="Installation excluded – buyer must source separately", evidence=[m["evidence"] for m in excluded])
    elif tbd:
        res.update(status="tbd", basis="Installation price TBD", evidence=[m["evidence"] for m in tbd])
    else:
        res.update(basis="No installation/commissioning pricing found")
    if not required:
        if res["status"] == "quoted":
            res["warnings"].append("Installation not required by project – quoted amount shown but excluded from comparison")
        res.update(status="not_required" if res["status"] != "quoted" else "quoted_not_required")
        res["comparison_amount"] = 0.0
    return res


MISSING_STATUSES = {"missing", "excluded", "tbd"}


def evaluate_quote(quote: dict, project: dict) -> dict:
    base_cur = (project.get("base_currency") or "USD").upper()
    fx = {k.upper(): float(v) for k, v in (project.get("fx_rates") or {}).items() if v}
    include_tax = project.get("include_tax", True)
    req_install = project.get("requires_installation", False)
    required_items = project.get("required_items") or []
    cur = quote.get("currency")
    supplier = quote["supplier"]["value"] or quote["document"]
    warnings = list(quote.get("warnings", []))
    risks: list[str] = []
    missing: list[str] = []
    breakdown: list[dict] = []

    # ---- line items & quantity normalisation
    items = []
    for it in quote["line_items"]:
        items.append(dict(it, normalized_quantity=it["quantity"], normalized_line_total=it["line_total"], matched_requirement=None))
    qty_checks = []
    for req in required_items:
        best, score = None, 0.0
        for it in items:
            s = _similarity(req.get("name", ""), f"{it['description']} {it.get('model') or ''}")
            if s > score:
                best, score = it, s
        rq = float(req.get("quantity") or 0) or None
        if best is None or score < 0.34:
            qty_checks.append({"item": req.get("name"), "required": rq, "quoted": None, "status": "not_quoted"})
            missing.append(f"Required item not quoted: {req.get('name')}")
            continue
        best["matched_requirement"] = req.get("name")
        status = "match"
        if rq and best["quantity"] is not None and abs(best["quantity"] - rq) > 1e-9:
            status = "normalized"
            if best["unit_price"] is not None:
                best["normalized_quantity"] = rq
                best["normalized_line_total"] = round(best["unit_price"] * rq, 2)
                warnings.append(f"Quantity for '{req.get('name')}' quoted as {best['quantity']:g}, required {rq:g} – "
                                f"normalised to {rq:g} × unit price {best['unit_price']:,.2f}")
        elif best["quantity"] is None:
            status = "unknown"
            missing.append(f"Quantity not stated for {req.get('name')}")
        qty_checks.append({"item": req.get("name"), "required": rq, "quoted": best["quantity"], "status": status,
                           "evidence": best["evidence"]})
    unpriced = [it for it in items if it["unit_price"] is None and it["line_total"] is None]
    for it in unpriced:
        missing.append(f"No price for line item: {it['description'][:60]}")
    for it in items:
        for w in it.get("warnings", []):
            if "conflict" in w.lower():
                risks.append(f"{it['description'][:50]}: {w}")
    items_subtotal = round(sum((it["normalized_line_total"] or 0.0) for it in items), 2)
    quoted_subtotal = round(sum((it["line_total"] or 0.0) for it in items), 2)
    breakdown.append({"label": "Equipment / line items (normalised quantities)", "amount": items_subtotal,
                      "note": f"{len(items)} line item(s)"})
    if not items:
        missing.append("No priced line items extracted")

    discounts = quote["stated_totals"].get("discounts", [])
    disc_total = round(sum(d["value"] for d in discounts), 2)
    if disc_total:
        breakdown.append({"label": "Discounts", "amount": disc_total, "note": "Stated in quotation"})

    freight = resolve_freight(quote)
    taxable_base = items_subtotal + disc_total + (freight["amount"] or 0.0)
    tax = resolve_tax(quote, include_tax, taxable_base)
    install = resolve_installation(quote, req_install)
    charges = {"freight": freight, "tax": tax, "installation": install}
    for key, ch in charges.items():
        warnings += ch["warnings"]
        amt = ch.get("comparison_amount", ch["amount"])
        if ch["status"] in MISSING_STATUSES:
            missing.append(f"{key.capitalize()} cost not priced ({ch['status']})")
            breakdown.append({"label": key.capitalize(), "amount": None, "note": f"NOT PRICED – {ch['basis']}"})
        else:
            breakdown.append({"label": key.capitalize(), "amount": amt or 0.0, "note": ch["basis"]})

    known_total = round(items_subtotal + disc_total + sum((c.get("comparison_amount", c["amount"]) or 0.0)
                                                         for c in charges.values() if c["status"] not in MISSING_STATUSES), 2)

    # ---- stated total / subtotal cross-checks (use quoted, not normalised, quantities)
    st = quote["stated_totals"]
    if st.get("subtotal") and items:
        if abs(st["subtotal"]["value"] - quoted_subtotal) > max(1.0, 0.005 * st["subtotal"]["value"]):
            risks.append(f"Stated subtotal {st['subtotal']['value']:,.2f} ≠ sum of line items {quoted_subtotal:,.2f}")
    if st.get("total"):
        stated = st["total"]["value"]
        q_known = quoted_subtotal + disc_total + sum((c["amount"] or 0.0) for c in charges.values()
                                                    if c["status"] not in MISSING_STATUSES)
        q_no_tax = q_known - (tax["amount"] or 0.0)
        if not any(abs(stated - v) <= max(1.0, 0.005 * stated) for v in (q_known, q_no_tax)):
            risks.append(f"Stated total {stated:,.2f} does not reconcile with extracted components ({q_known:,.2f}) – "
                         f"possible hidden or missing charges")

    # ---- currency
    fx_info = {"quote_currency": cur, "base_currency": base_cur, "rate": None, "source": None}
    comparable_known = None
    if cur is None:
        missing.append("Quote currency unknown")
    elif cur == base_cur:
        fx_info.update(rate=1.0, source="same currency")
        comparable_known = known_total
    elif cur in fx:
        fx_info.update(rate=fx[cur], source=f"User-entered project rate 1 {cur} = {fx[cur]} {base_cur}")
        comparable_known = round(known_total * fx[cur], 2)
    else:
        missing.append(f"No exchange rate configured for {cur} → {base_cur}")

    # ---- exclusions & terms risks
    for ex in quote.get("exclusions", []):
        risks.append(f"Exclusion: {ex['text'][:120]}")
    terms = quote.get("terms", {})
    if not terms.get("payment_terms", {}).get("value"):
        risks.append("Payment terms not stated")
    else:
        pt = terms["payment_terms"]["value"]
        adv = re.search(r"(\d{2,3})\s*%\s*(?:advance|with order|upfront|down payment|deposit)", pt, re.I)
        if adv and int(adv.group(1)) >= 30:
            risks.append(f"High advance payment required ({adv.group(1)}%)")
    if not terms.get("warranty", {}).get("value"):
        risks.append("Warranty not stated")
    if not quote["incoterm"]["value"]:
        risks.append("Delivery terms (Incoterm) not stated")
    if quote.get("unreadable_pages"):
        risks.append(f"Unreadable pages {quote['unreadable_pages']} – content not evaluated")

    complete = not missing and comparable_known is not None
    status = "COMPLETE" if complete else ("NOT_COMPARABLE" if comparable_known is None else "INCOMPLETE")

    # ---- confidence (extraction quality, not completeness)
    conf = 0.92
    reasons = []
    if quote["supplier"]["confidence"] < 0.8:
        conf -= 0.08
        reasons.append("supplier name taken from letterhead (no explicit 'Supplier:' label)")
    if quote.get("ocr_used"):
        conf -= 0.15
        reasons.append("OCR used on scanned pages")
    n_amb = sum(1 for w in warnings if "ambiguous" in w.lower() or "words" in w.lower())
    if n_amb:
        conf -= min(0.15, 0.05 * n_amb)
        reasons.append(f"{n_amb} ambiguous number/date format(s)")
    n_conf = sum(1 for r in risks if "≠" in r or "reconcile" in r or "conflict" in r.lower())
    if n_conf:
        conf -= min(0.25, 0.1 * n_conf)
        reasons.append(f"{n_conf} arithmetic/consistency conflict(s)")
    if any("free text" in w for it in items for w in it.get("warnings", [])):
        conf -= 0.1
        reasons.append("line items parsed from free text")
    if not items:
        conf -= 0.4
        reasons.append("no line items found")
    conf = max(0.05, min(0.95, conf))

    return {
        "supplier": supplier,
        "document": quote["document"],
        "currency": cur,
        "incoterm": quote["incoterm"],
        "line_items": items,
        "quantity_checks": qty_checks,
        "items_subtotal": items_subtotal,
        "discounts": disc_total,
        "charges": charges,
        "known_total": known_total,
        "known_total_base": comparable_known,
        "comparable_total": comparable_known if complete else None,
        "fx": fx_info,
        "breakdown": breakdown,
        "missing": missing,
        "risks": risks,
        "warnings": warnings,
        "exclusions": quote.get("exclusions", []),
        "terms": terms,
        "status": status,
        "complete": complete,
        "confidence": round(conf, 2),
        "confidence_reasons": reasons or ["all key commercial fields extracted with evidence"],
    }


def run(quotes: list[dict], project: dict) -> dict:
    """Evaluate all quotes and rank them. Returns structured JSON."""
    evals = [evaluate_quote(q, project) for q in quotes]
    complete = sorted([e for e in evals if e["complete"]], key=lambda e: e["comparable_total"])
    lowest = complete[0] if complete else None
    base = (project.get("base_currency") or "USD").upper()
    for e in evals:
        e["rank_complete"] = complete.index(e) + 1 if e in complete else None
        e["explanation"] = _explain(e, lowest, base)
    return {
        "agent": AGENT_NAME,
        "version": AGENT_VERSION,
        "base_currency": base,
        "suppliers": evals,
        "lowest_complete_bid": lowest["supplier"] if lowest else None,
        "lowest_complete_total": lowest["comparable_total"] if lowest else None,
        "notes": [
            "Missing costs are never assumed to be zero; incomplete bids show a known-cost floor only.",
            "DDP/delivered terms: freight counted as included – not added again.",
            "Currency conversion only uses rates entered in the project settings.",
        ],
    }


def _explain(e: dict, lowest: Optional[dict], base: str) -> str:
    fmt = lambda v: f"{base} {v:,.2f}"  # noqa: E731
    if e["status"] == "NOT_COMPARABLE":
        return "Cannot be compared: " + "; ".join(e["missing"])
    if not e["complete"]:
        floor = e["known_total_base"]
        txt = f"Incomplete – known costs total at least {fmt(floor)}, but " + "; ".join(e["missing"]) + "."
        if lowest and floor is not None and floor < lowest["comparable_total"]:
            txt += (f" Its known-cost floor is {fmt(lowest['comparable_total'] - floor)} below the lowest complete bid, "
                    f"so it could become cheapest once missing costs are confirmed.")
        elif lowest and floor is not None:
            txt += f" Even before missing costs it is already {fmt(floor - lowest['comparable_total'])} above the lowest complete bid."
        return txt
    if lowest is e:
        return f"Lowest complete comparable bid at {fmt(e['comparable_total'])}."
    diff = e["comparable_total"] - lowest["comparable_total"]
    drivers = []
    lb = {b["label"]: (b["amount"] or 0) for b in lowest["breakdown"]}
    rate = e["fx"]["rate"] or 1
    lrate = lowest["fx"]["rate"] or 1
    for b in e["breakdown"]:
        d = (b["amount"] or 0) * rate - lb.get(b["label"], 0) * lrate
        if abs(d) >= 0.01 * max(1, abs(diff)):
            drivers.append(f"{b['label']} {'+' if d > 0 else '−'}{base} {abs(d):,.0f}")
    return (f"{fmt(diff)} ({diff / lowest['comparable_total'] * 100:.1f}%) more than {lowest['supplier']}. "
            f"Main differences: {', '.join(drivers) or 'spread across items'}.")
