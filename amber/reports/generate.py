"""PDF (reportlab) and Excel (openpyxl) report generation.

Report kinds: comparison, technical, commercial, recommendation, evidence, full.
"""
from __future__ import annotations

import io
from datetime import datetime
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

KINDS = {
    "comparison": "Supplier Comparison Report",
    "technical": "Technical Compliance Report",
    "commercial": "Commercial Evaluation Report",
    "recommendation": "Final Procurement Recommendation",
    "evidence": "Evidence and Audit Report",
    "full": "Complete Procurement Evaluation Report",
}
SECTIONS = {
    "comparison": ["recommendation_brief", "comparison"],
    "technical": ["technical"],
    "commercial": ["commercial"],
    "recommendation": ["recommendation", "comparison"],
    "evidence": ["evidence", "audit"],
    "full": ["recommendation", "comparison", "commercial", "technical", "evidence", "audit"],
}
NAVY = colors.HexColor("#14213d")
STATUS_COLORS = {"COMPLIANT": "#d1fae5", "NON_COMPLIANT": "#fee2e2", "UNKNOWN": "#fef3c7"}


def _money(v, cur="") -> str:
    return "—" if v is None else f"{cur + ' ' if cur else ''}{v:,.2f}"


def _charge(ch: dict) -> str:
    if ch["status"] in ("missing", "excluded", "tbd"):
        return f"MISSING ({ch['status']})"
    if ch["status"] in ("not_compared", "not_required"):
        return ch["status"].replace("_", " ")
    if ch["status"] == "included":
        return "Included"
    return _money(ch["amount"])


def _ev(ev: Optional[dict]) -> str:
    if not ev:
        return "No evidence"
    v = "" if ev.get("verified", True) else " [UNVERIFIED]"
    return f"{ev['doc']} – {ev.get('page_label') or 'p.' + str(ev['page'])}: \"{ev['snippet'][:120]}\"{v}"


# ======================================================================= PDF
def generate_pdf(result: dict, project: dict, kind: str = "full", approvals: Optional[list] = None,
                 audit: Optional[list] = None) -> bytes:
    if kind not in KINDS:
        raise ValueError(f"Unknown report kind '{kind}'")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=KINDS[kind], author="AMBER")
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["Normal"], fontSize=7.5, leading=9)
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=9, leading=11.5)
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=NAVY, fontSize=18)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=NAVY)
    P = lambda t, s=small: Paragraph(_esc(str(t)), s)  # noqa: E731

    def table(rows, widths=None, status_col=None):
        data = [[P(c) if not isinstance(c, Paragraph) else c for c in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                 ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        if status_col is not None:
            for i, r in enumerate(rows[1:], start=1):
                c = STATUS_COLORS.get(str(r[status_col]))
                if c:
                    style.append(("BACKGROUND", (status_col, i), (status_col, i), colors.HexColor(c)))
        t.setStyle(TableStyle(style))
        # header cells need white text
        for j, c in enumerate(rows[0]):
            data[0][j] = Paragraph(f"<font color='white'><b>{_esc(str(c))}</b></font>", small)
        return t

    d = result["decision"]
    base = d["base_currency"]
    story = [Paragraph(f"AMBER – {KINDS[kind]}", h1),
             P(f"Project: {project.get('name')} &nbsp; | &nbsp; Generated {datetime.now():%Y-%m-%d %H:%M} &nbsp; | "
               f"&nbsp; Evaluation run {result.get('finished', '')} &nbsp; | &nbsp; Mode: {result.get('mode')}", body),
             Spacer(1, 6)]
    if "DEMO" in str(project.get("name", "")).upper():
        story.append(P("DEMONSTRATION DATA – all suppliers and prices are fictional.", body))
    for sec in SECTIONS[kind]:
        if sec in ("recommendation", "recommendation_brief"):
            story += [Paragraph("Recommendation", h2),
                      P(f"<b>Outcome: {d['outcome']}</b>", body),
                      P(f"Leading candidate: {d['leading_candidate'] or 'None'} &nbsp; | &nbsp; Confidence: "
                        f"{d['confidence_level']} ({d['confidence']:.0%})", body)]
            story += [P("• " + x, body) for x in d["explanation"]]
            if sec == "recommendation":
                story.append(Paragraph("Unresolved issues", h2))
                story += [P("• " + x, body) for x in d["unresolved_issues"]] or [P("None recorded.", body)]
                story.append(P("Confidence basis: " + "; ".join(d["confidence_reasons"]), body))
                if result.get("llm_summary") and result["llm_summary"].get("text"):
                    story += [Paragraph("AI-generated summary (verify against evidence)", h2), P(result["llm_summary"]["text"], body)]
                story.append(Paragraph("Human approval", h2))
                if approvals:
                    story += [P(f"{a['decision'].upper()} by {a['approver']} on "
                                f"{datetime.fromtimestamp(a['created']):%Y-%m-%d %H:%M}: {a.get('comment') or ''}", body) for a in approvals]
                else:
                    story.append(P("NOT YET APPROVED – no purchase order may be issued on the basis of this report.", body))
            story.append(Spacer(1, 6))
        elif sec == "comparison":
            rows = [["Supplier", "Status", f"Equipment", "Freight", "Tax", "Installation", f"Comparable total ({base})",
                     "Technical", "Missing information", "Commercial risks"]]
            for r in d["suppliers"]:
                rows.append([r["supplier"], r["status"], _money(r["quoted_price"], r["currency"] or ""), _charge(r["freight"]),
                             _charge(r["tax"]), _charge(r["installation"]),
                             _money(r["comparable_total"]) if r["comparable_total"] is not None
                             else f"≥ {_money(r['known_total_base'])} (incomplete)" if r["known_total_base"] is not None else "N/A",
                             r["technical"], "; ".join(r["missing"]) or "None",
                             "; ".join(r["issues"][:4]) or "None"])
            story += [Paragraph("Supplier comparison", h2),
                      table(rows, [32 * mm, 30 * mm, 26 * mm, 22 * mm, 20 * mm, 22 * mm, 30 * mm, 28 * mm, 30 * mm, 33 * mm]),
                      Spacer(1, 6)]
        elif sec == "commercial":
            story.append(Paragraph("Commercial evaluation (Bid Leveling Agent)", h2))
            for e in result["bid_leveling"]["suppliers"]:
                story.append(P(f"<b>{e['supplier']}</b> – {e['status']} – currency {e['currency']} – "
                               f"Incoterm {e['incoterm']['value'] or 'not stated'} – confidence {e['confidence']:.0%}", body))
                rows = [["Description", "Model", "Qty", "Unit price", "Line total (normalised)", "Evidence"]]
                for it in e["line_items"]:
                    rows.append([it["description"], it.get("model") or "", f"{it['normalized_quantity'] or '—'}",
                                 _money(it["unit_price"]), _money(it["normalized_line_total"]), _ev(it["evidence"])])
                story.append(table(rows, [60 * mm, 25 * mm, 12 * mm, 25 * mm, 30 * mm, 120 * mm]))
                rows = [["Cost element", "Amount", "Basis"]] + [[b["label"], _money(b["amount"]) if b["amount"] is not None else "NOT PRICED", b["note"]] for b in e["breakdown"]]
                rows.append(["Known total (quote currency)", _money(e["known_total"], e["currency"] or ""), ""])
                rows.append([f"Comparable total ({base})", _money(e["comparable_total"]) if e["comparable_total"] is not None else "N/A – incomplete",
                             e["fx"]["source"] or ""])
                story += [Spacer(1, 3), table(rows, [70 * mm, 35 * mm, 165 * mm])]
                story.append(P("Explanation: " + e["explanation"], body))
                for w in e["missing"] + e["risks"] + e["warnings"]:
                    story.append(P("• " + w))
                story.append(Spacer(1, 8))
        elif sec == "technical":
            story.append(Paragraph("Technical compliance (Spec Compliance Agent)", h2))
            reqs = result["spec_compliance"]["requirements"]
            rows = [["ID", "Requirement", "Critical"] + [s["supplier"] for s in result["spec_compliance"]["suppliers"]]]
            for r in reqs:
                row = [r["id"], r["text"][:90], "Yes" if r["critical"] else "No"]
                for s in result["spec_compliance"]["suppliers"]:
                    x = next((y for y in s["results"] if y["requirement_id"] == r["id"]), None)
                    row.append(x["status"] if x else "—")
                rows.append(row)
            n = len(rows[0]) - 3
            w = (270 - 100) / max(1, n)
            story += [table(rows, [18 * mm, 70 * mm, 12 * mm] + [w * mm] * n), Spacer(1, 6)]
            for s in result["spec_compliance"]["suppliers"]:
                story.append(P(f"<b>{s['supplier']}</b> – overall {s['overall']}", body))
                rows = [["ID", "Status", "Found", "Reason", "Evidence", "Conf."]]
                for x in s["results"]:
                    rows.append([x["requirement_id"], x["status"], x["found_value"] or "—", x["reason"], _ev(x["evidence"]), f"{x['confidence']:.0%}"])
                story += [table(rows, [18 * mm, 26 * mm, 22 * mm, 90 * mm, 100 * mm, 12 * mm], status_col=1), Spacer(1, 6)]
        elif sec == "evidence":
            v = result["validation"]
            story += [Paragraph("Evidence verification", h2),
                      P(f"{v['evidence_checked']} evidence references checked against the cited document page; "
                        f"{v['evidence_failed']} failed (verification rate {v['verification_rate']:.0%}).", body)]
            for f in v["failures"]:
                story.append(P(f"• {f}"))
            story.append(Paragraph("Agent execution", h2))
            rows = [["Step", "Agent", "Status", "Duration (ms)"]] + [[s["name"], s["agent"], s["status"], s.get("duration_ms", "")] for s in result["steps"]]
            story.append(table(rows, [90 * mm, 50 * mm, 30 * mm, 30 * mm]))
            rows = [["MCP tool call", "OK", "Duration (ms)", "Error"]] + [[c["tool"], "yes" if c["ok"] else "no", c["duration_ms"], c["error"] or ""] for c in result.get("tool_calls", [])]
            story += [Spacer(1, 4), table(rows, [70 * mm, 20 * mm, 30 * mm, 150 * mm])]
        elif sec == "audit":
            story.append(Paragraph("Audit trail", h2))
            rows = [["Time", "Actor", "Action", "Detail"]]
            for a in (audit or [])[:150]:
                rows.append([datetime.fromtimestamp(a["created"]).strftime("%Y-%m-%d %H:%M:%S"), a["actor"], a["action"], (a["detail"] or "")[:200]])
            story.append(table(rows, [35 * mm, 30 * mm, 45 * mm, 160 * mm]) if len(rows) > 1 else P("No audit entries.", body))
        story.append(Spacer(1, 4))
    story.append(P("Generated by AMBER – AI Procurement Assistant. Decisions require human approval; verify evidence before award.", small))
    doc.build(story)
    return buf.getvalue()


def _esc(t: str) -> str:
    # allow a few simple tags we generate ourselves, escape the rest
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for tag in ("b", "/b"):
        t = t.replace(f"&lt;{tag}&gt;", f"<{tag}>")
    return t.replace("&amp;nbsp;", "&nbsp;")


# ===================================================================== Excel
HEAD_FILL = PatternFill("solid", fgColor="14213D")
HEAD_FONT = Font(color="FFFFFF", bold=True)
FILLS = {k: PatternFill("solid", fgColor=v.lstrip("#")) for k, v in STATUS_COLORS.items()}


def _sheet(wb: Workbook, title: str, rows: list[list], status_col: Optional[int] = None, widths: Optional[list] = None):
    ws = wb.create_sheet(title[:31])
    for r in rows:
        ws.append([("" if c is None else c) for c in r])
    for c in ws[1]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        if status_col is not None and row[status_col].value in FILLS:
            row[status_col].fill = FILLS[row[status_col].value]
    for i in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths[i - 1] if widths and i - 1 < len(widths) else 22)
    ws.freeze_panes = "A2"
    return ws


def generate_xlsx(result: dict, project: dict, kind: str = "full", approvals: Optional[list] = None,
                  audit: Optional[list] = None) -> bytes:
    if kind not in KINDS:
        raise ValueError(f"Unknown report kind '{kind}'")
    wb = Workbook()
    wb.remove(wb.active)
    d = result["decision"]
    base = d["base_currency"]
    secs = SECTIONS[kind]
    if any(s.startswith("recommendation") for s in secs):
        rows = [["Field", "Value"], ["Project", project.get("name")], ["Outcome", d["outcome"]],
                ["Leading candidate", d["leading_candidate"] or "None"], ["Recommended supplier", d["recommended_supplier"] or "None (not confirmed)"],
                ["Confidence", f"{d['confidence_level']} ({d['confidence']:.0%})"],
                ["Confidence basis", "; ".join(d["confidence_reasons"])], ["Mode", result.get("mode")],
                ["Human approval", "; ".join(f"{a['decision']} by {a['approver']}" for a in (approvals or [])) or "NOT YET APPROVED"]]
        rows += [["Reasoning", x] for x in d["explanation"]]
        rows += [["Unresolved issue", x] for x in d["unresolved_issues"]]
        _sheet(wb, "Recommendation", rows, widths=[24, 120])
    if "comparison" in secs:
        rows = [["Supplier", "Decision status", "Quote currency", "Equipment (quote cur.)", "Freight", "Tax", "Installation",
                 "Known total (quote cur.)", f"Known total ({base})", f"Comparable total ({base})", "Technical", "Missing information", "Commercial risks"]]
        for r in d["suppliers"]:
            rows.append([r["supplier"], r["status"], r["currency"], r["quoted_price"], _charge(r["freight"]), _charge(r["tax"]),
                         _charge(r["installation"]), r["known_total"], r["known_total_base"], r["comparable_total"] if r["comparable_total"] is not None else "INCOMPLETE",
                         r["technical"], "; ".join(r["missing"]), "; ".join(r["issues"])])
        ws = _sheet(wb, "Supplier Comparison", rows, widths=[30, 34, 10, 16, 16, 16, 16, 18, 18, 20, 24, 40, 60])
        for row in ws.iter_rows(min_row=2):
            for idx in (3, 7, 8, 9):
                if isinstance(row[idx].value, (int, float)):
                    row[idx].number_format = "#,##0.00"
    if "commercial" in secs:
        rows = [["Supplier", "Element", "Amount (quote currency)", "Basis / note", "Status"]]
        for e in result["bid_leveling"]["suppliers"]:
            for b in e["breakdown"]:
                rows.append([e["supplier"], b["label"], b["amount"] if b["amount"] is not None else "NOT PRICED", b["note"], e["status"]])
            rows.append([e["supplier"], f"Comparable total ({base})", e["comparable_total"] if e["comparable_total"] is not None else "N/A", e["fx"]["source"] or "", e["status"]])
            rows.append([e["supplier"], "Explanation", "", e["explanation"], ""])
        _sheet(wb, "Commercial Evaluation", rows, widths=[30, 36, 20, 90, 16])
        rows = [["Supplier", "Description", "Model", "Qty quoted", "Qty normalised", "Unit price", "Line total (normalised)", "Evidence", "Warnings"]]
        for e in result["bid_leveling"]["suppliers"]:
            for it in e["line_items"]:
                rows.append([e["supplier"], it["description"], it.get("model"), it["quantity"], it["normalized_quantity"], it["unit_price"],
                             it["normalized_line_total"], _ev(it["evidence"]), "; ".join(it["warnings"])])
        _sheet(wb, "Line Items", rows, widths=[28, 40, 16, 10, 12, 14, 18, 70, 40])
    if "technical" in secs:
        rows = [["Supplier", "Req ID", "Requirement", "Critical", "Status", "Found value", "Reason", "Evidence", "Confidence"]]
        for s in result["spec_compliance"]["suppliers"]:
            for x in s["results"]:
                rows.append([s["supplier"], x["requirement_id"], x["requirement"], "Yes" if x["critical"] else "No", x["status"],
                             x["found_value"], x["reason"], _ev(x["evidence"]), x["confidence"]])
        _sheet(wb, "Technical Compliance", rows, status_col=4, widths=[28, 10, 45, 9, 16, 16, 70, 70, 11])
    if "evidence" in secs:
        rows = [["Supplier", "Item", "Document", "Page", "Snippet", "Verified", "Verification note"]]
        for s in result["spec_compliance"]["suppliers"]:
            for x in s["results"]:
                ev = x.get("evidence")
                if ev:
                    rows.append([s["supplier"], x["requirement_id"], ev["doc"], ev.get("page_label"), ev["snippet"], ev.get("verified"), ev.get("verification")])
        for e in result["bid_leveling"]["suppliers"]:
            for it in e["line_items"]:
                ev = it["evidence"]
                rows.append([e["supplier"], "line item", ev["doc"], ev.get("page_label"), ev["snippet"], ev.get("verified"), ev.get("verification")])
        _sheet(wb, "Evidence", rows, widths=[28, 12, 30, 16, 80, 10, 40])
        rows = [["Step", "Agent", "Status", "Duration ms"]] + [[s["name"], s["agent"], s["status"], s.get("duration_ms")] for s in result["steps"]]
        rows += [["MCP: " + c["tool"], "tool", "ok" if c["ok"] else "error", c["duration_ms"]] for c in result.get("tool_calls", [])]
        _sheet(wb, "Agent Execution", rows, widths=[45, 22, 12, 14])
    if "audit" in secs:
        rows = [["Time", "Actor", "Action", "Detail"]] + [[datetime.fromtimestamp(a["created"]).strftime("%Y-%m-%d %H:%M:%S"), a["actor"], a["action"], a["detail"]] for a in (audit or [])]
        _sheet(wb, "Audit Trail", rows, widths=[20, 18, 26, 100])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
