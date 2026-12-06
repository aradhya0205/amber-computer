"""Editable email drafts. AMBER never sends email or issues purchase orders –
drafts must be reviewed, edited and sent by a person."""
from __future__ import annotations

import uuid
from typing import Optional

EMAIL_TYPES = {
    "missing_freight": "Request for missing freight / delivery charges",
    "missing_costs": "Request for missing commercial information",
    "technical_clarification": "Request for technical clarification",
    "revised_quotation": "Request for revised quotation",
    "delivery_confirmation": "Request to confirm delivery date",
    "award_recommendation": "Award recommendation (internal – for human review)",
}

SIGNATURE = "\n\nKind regards,\n[Your name]\nProcurement Team\n[Company]\n"
FOOTER = "\n\n— Draft prepared by AMBER AI Procurement Assistant. Review and edit before sending. Not sent automatically."


def _draft(supplier: Optional[str], etype: str, subject: str, body: str, reasons: list[str]) -> dict:
    return {"id": uuid.uuid4().hex[:12], "supplier": supplier, "type": etype, "type_label": EMAIL_TYPES[etype],
            "to": "", "subject": subject, "body": body + SIGNATURE + FOOTER, "status": "draft",
            "generated_because": reasons}


def _ref(project: dict, e: dict) -> str:
    qn = (e.get("terms", {}).get("quote_number") or {}).get("value")
    return f"your quotation {qn}" if qn else f"your quotation ({e['document']})"


def generate_for(etype: str, project: dict, e: dict, s: Optional[dict], decision: dict) -> dict:
    pname = project.get("name", "our project")
    sup = e.get("supplier")
    ref = _ref(project, e) if e else ""
    if etype == "missing_freight":
        fr = e["charges"]["freight"]
        inc = e["incoterm"]["value"] or "not stated"
        body = (f"Dear {sup} team,\n\nThank you for {ref} for {pname}.\n\nTo complete our commercial evaluation we need "
                f"the freight / delivery charge to site. Your quotation states delivery terms: {inc}, and freight is "
                f"currently {fr['status'].upper()} ({fr['basis']}).\n\nPlease confirm:\n"
                f"1. The freight cost to site (amount and currency), or written confirmation that it is included.\n"
                f"2. The applicable Incoterm (e.g. DDP / DAP site).\n3. Any packaging, insurance or offloading charges.\n\n"
                f"Until this is received your bid is marked as provisional.")
        return _draft(sup, etype, f"{pname} – freight charges required for {ref}", body, [fr["basis"]])
    if etype == "missing_costs":
        items = "\n".join(f"- {m}" for m in e["missing"])
        body = (f"Dear {sup} team,\n\nThank you for {ref} for {pname}. The following information is missing or "
                f"unclear, so we cannot yet compare your offer on a like-for-like basis:\n\n{items}\n\n"
                f"Please provide the missing prices (or confirm they are included) in writing.")
        return _draft(sup, etype, f"{pname} – missing commercial information in {ref}", body, e["missing"])
    if etype == "technical_clarification":
        rows = [r for r in (s["results"] if s else []) if r["status"] in ("UNKNOWN", "NON_COMPLIANT")]
        lines = "\n".join(f"- {r['requirement_id']} {r['label'] or ''}: {r['requirement']}\n  Our finding: {r['reason']}"
                          for r in rows)
        body = (f"Dear {sup} team,\n\nWe are reviewing {ref} against the technical specification for {pname}. "
                f"We could not confirm the following requirements from the documents provided:\n\n{lines}\n\n"
                f"Please provide datasheets, certificates (e.g. listing certificates) or written confirmation, "
                f"with document and page references where possible.")
        return _draft(sup, etype, f"{pname} – technical clarification required", body,
                      [f"{r['requirement_id']}: {r['status']}" for r in rows])
    if etype == "revised_quotation":
        reasons = []
        if s:
            reasons += [f"{r['requirement_id']} {r['label'] or ''}: {r['reason']}" for r in s["results"] if r["status"] == "NON_COMPLIANT"]
        reasons += [f"Quantity: quoted {q['quoted']:g}, required {q['required']:g} for {q['item']}"
                    for q in e.get("quantity_checks", []) if q["status"] == "normalized" and q["quoted"] is not None]
        lines = "\n".join(f"- {r}" for r in reasons)
        body = (f"Dear {sup} team,\n\nThank you for {ref} for {pname}. Your offer does not currently align with our "
                f"requirements on the following points:\n\n{lines}\n\nIf you are able to offer a compliant solution, "
                f"please submit a revised quotation itemising equipment, freight, taxes and installation separately.")
        return _draft(sup, etype, f"{pname} – request for revised quotation", body, reasons)
    if etype == "delivery_confirmation":
        req = project.get("required_delivery_date") or "[required date]"
        cur = (e.get("terms", {}).get("delivery") or {}).get("value") or "not stated"
        body = (f"Dear {sup} team,\n\nRegarding {ref} for {pname}: equipment is required on site no later than {req}. "
                f"Your quotation states: \"{cur}\".\n\nPlease confirm in writing the delivery date to site you can "
                f"commit to, based on an order date of [order date], and any conditions that apply.")
        return _draft(sup, etype, f"{pname} – please confirm delivery date", body, [f"Delivery: {cur}"])
    if etype == "award_recommendation":
        d = decision
        base = d["base_currency"]
        lines = "\n".join(f"- {x}" for x in d["explanation"])
        issues = "\n".join(f"- {x}" for x in d["unresolved_issues"]) or "- None recorded"
        table = "\n".join(
            f"- {r['supplier']}: {r['status']}; comparable total "
            f"{(base + ' ' + format(r['comparable_total'], ',.2f')) if r['comparable_total'] is not None else 'N/A (incomplete)'}"
            for r in d["suppliers"])
        body = (f"INTERNAL – DRAFT FOR HUMAN REVIEW – THIS IS NOT AN AWARD OR PURCHASE ORDER\n\n"
                f"Project: {pname}\nOutcome: {d['outcome']}\nLeading candidate: {d['leading_candidate'] or 'none'}\n"
                f"Confidence: {d['confidence_level']} ({d['confidence']:.0%})\n\nReasoning:\n{lines}\n\n"
                f"Supplier summary:\n{table}\n\nUnresolved issues:\n{issues}\n\n"
                f"Approval requested from: [approver]. No purchase order will be issued until approved.")
        return _draft(None, etype, f"{pname} – award recommendation for approval ({d['outcome']})", body, [d["outcome"]])
    raise ValueError(f"Unknown email type '{etype}'")


def generate_drafts(project: dict, decision: dict, bid: dict, spec: dict) -> list[dict]:
    spec_by = {s["supplier"]: s for s in spec["suppliers"]}
    dec_by = {r["supplier"]: r for r in decision["suppliers"]}
    out = []
    for e in bid["suppliers"]:
        s = spec_by.get(e["supplier"])
        d = dec_by.get(e["supplier"], {})
        if e["charges"]["freight"]["status"] in ("missing", "excluded", "tbd"):
            out.append(generate_for("missing_freight", project, e, s, decision))
        other_missing = [m for m in e["missing"] if not m.lower().startswith("freight")]
        if other_missing:
            out.append(generate_for("missing_costs", project, e, s, decision))
        if s and (s["summary"]["critical_unknown"] or any(r["status"] == "UNKNOWN" for r in s["results"])) \
                and d.get("status") != "BLOCKED – TECHNICAL NON-COMPLIANCE":
            out.append(generate_for("technical_clarification", project, e, s, decision))
        if (s and s["summary"]["critical_non_compliant"]) or any(q["status"] == "normalized" for q in e.get("quantity_checks", [])):
            out.append(generate_for("revised_quotation", project, e, s, decision))
        if any("delivery" in i.lower() for i in d.get("issues", [])):
            out.append(generate_for("delivery_confirmation", project, e, s, decision))
    # Award recommendation only when evidence is sufficient (outcome RECOMMENDED)
    if decision.get("outcome") == "RECOMMENDED" and decision.get("recommended_supplier"):
        out.append(generate_for("award_recommendation", project, {}, None, decision))
    return out
