"""AGENT 3 – Conductor / Orchestration Agent.

1. Reads the project (requirements, quantities, delivery, currency rules).
2. Calls specialist agents ONLY through the MCP-compatible tool registry.
3. Validates their outputs (schema + evidence verification against pages).
4. Combines commercial and technical results and applies decision rules.
5. Produces a recommendation with reasoning, confidence and open issues,
   plus draft supplier emails. Nothing is sent and no award is final until
   a human approves it.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Optional

from ..documents.extract import ExtractedDocument
from ..mcp_tools.registry import ToolRegistry, build_registry
from ..parsing.evidence import verify_evidence
from ..parsing.spec_parser import requirement_from_manual
from . import emails

AGENT_NAME = "conductor"

RECOMMENDED = "RECOMMENDED"
PROVISIONAL = "PROVISIONAL – ADDITIONAL INFORMATION REQUIRED"
BLOCKED = "BLOCKED – TECHNICAL NON-COMPLIANCE"
MANUAL = "MANUAL REVIEW REQUIRED"
NO_QUALIFIED = "NO QUALIFIED SUPPLIER"
QUALIFIED = "QUALIFIED"
OUTCOMES = [RECOMMENDED, PROVISIONAL, BLOCKED, MANUAL, NO_QUALIFIED]


class AgentOutputError(RuntimeError):
    pass


def _require(obj: dict, keys: list[str], where: str) -> None:
    missing = [k for k in keys if k not in obj]
    if missing:
        raise AgentOutputError(f"{where}: missing keys {missing}")


class Conductor:
    def __init__(self, registry: Optional[ToolRegistry] = None, llm=None):
        self.registry = registry or build_registry()
        self.llm = llm
        self.steps: list[dict] = []

    # ------------------------------------------------------------------ utils
    def _step(self, name: str, agent: str, fn):
        st = {"name": name, "agent": agent, "status": "running", "started": time.time()}
        self.steps.append(st)
        try:
            out = fn()
            st["status"] = "completed"
            return out
        except Exception as exc:
            st["status"] = "failed"
            st["error"] = str(exc)
            raise
        finally:
            st["duration_ms"] = round((time.time() - st["started"]) * 1000, 1)

    def _call(self, tool: str, args: dict) -> dict:
        res = self.registry.call_tool(tool, args)
        if res["isError"]:
            raise AgentOutputError(f"Tool {tool} failed: {res['content'][0]['text']}")
        return res["structuredContent"]

    # -------------------------------------------------------------------- run
    def run(self, project: dict, documents: list[dict]) -> dict:
        """documents: [{name, role: quote|specification|datasheet, supplier?, extracted: dict}]"""
        self.steps = []
        started = datetime.now().isoformat(timespec="seconds")
        extracted = {d["name"]: ExtractedDocument.from_dict(d["extracted"]) for d in documents}

        # 1. requirements
        def _requirements():
            reqs: list[dict] = []
            if project.get("requirements_override"):
                return project["requirements_override"]
            for d in documents:
                if d["role"] == "specification":
                    out = self._call("extract_requirements", {"document": d["extracted"]})
                    reqs += out["requirements"]
            for i, m in enumerate(project.get("manual_requirements") or [], start=1):
                if m.get("text"):
                    reqs.append(requirement_from_manual(m, i))
            return reqs
        requirements = self._step("Understand project requirements", AGENT_NAME, _requirements)

        # 2. parse quotations
        def _quotes():
            qs = []
            for d in documents:
                if d["role"] == "quote":
                    q = self._call("parse_quotation", {"document": d["extracted"],
                                                       "supplier_override": d.get("supplier") or "",
                                                       "currency_override": d.get("currency") or "",
                                                       "date_format": project.get("date_format") or "dmy"})
                    qs.append(q)
            return qs
        quotes = self._step("Extract supplier quotations", "document_intelligence", _quotes)
        if not quotes:
            raise AgentOutputError("No supplier quotations uploaded – nothing to evaluate.")
        names = [q["supplier"]["value"] or q["document"] for q in quotes]
        if len(set(names)) != len(names):  # duplicate supplier names: keep them distinct
            seen: dict[str, int] = {}
            for q in quotes:
                n = q["supplier"]["value"] or q["document"]
                seen[n] = seen.get(n, 0) + 1
                if seen[n] > 1:
                    q["supplier"]["value"] = f"{n} ({q['document']})"
                    q["supplier"]["warnings"].append("Duplicate supplier name – disambiguated by document")

        # 3. bid leveling agent (via MCP tool)
        bid = self._step("Bid Leveling Agent", "bid_leveling",
                         lambda: self._call("bid_leveling_evaluate", {"quotes": quotes, "project": project}))
        _require(bid, ["suppliers", "lowest_complete_bid", "base_currency"], "bid_leveling output")

        # 4. spec compliance agent (via MCP tool)
        supplier_docs: dict[str, list[dict]] = {}
        for q in quotes:
            sname = q["supplier"]["value"] or q["document"]
            supplier_docs[sname] = [next(d["extracted"] for d in documents if d["name"] == q["document"])]
        for d in documents:
            if d["role"] == "datasheet" and d.get("supplier"):
                match = _match_supplier(d["supplier"], list(supplier_docs))
                if match:
                    supplier_docs[match].append(d["extracted"])
        spec = self._step("Spec Compliance Agent", "spec_compliance",
                          lambda: self._call("spec_compliance_evaluate", {
                              "requirements": requirements, "supplier_documents": supplier_docs,
                              "quotes_by_supplier": {q["supplier"]["value"] or q["document"]: q for q in quotes}}))
        _require(spec, ["suppliers", "requirements"], "spec_compliance output")

        # 5. validate outputs – evidence verification
        validation = self._step("Validate agent outputs & evidence", AGENT_NAME,
                                lambda: self._validate(bid, spec, extracted))

        # 6. combine + decide
        decision = self._step("Combine results & decide", AGENT_NAME,
                              lambda: self._decide(project, bid, spec, validation))

        # 7. communications (drafts only)
        drafts = self._step("Prepare supplier communications (drafts)", AGENT_NAME,
                            lambda: emails.generate_drafts(project, decision, bid, spec))

        # 8. optional LLM narrative (clearly labelled)
        narrative = None
        if self.llm is not None:
            try:
                narrative = self._step("LLM executive summary", "llm", lambda: self.llm.summarize(decision))
            except Exception as exc:
                narrative = {"text": None, "error": str(exc)}

        return {
            "project": {k: project.get(k) for k in ("name", "base_currency", "include_tax", "requires_installation",
                                                    "required_delivery_date", "fx_rates", "required_items")},
            "started": started,
            "finished": datetime.now().isoformat(timespec="seconds"),
            "requirements": requirements,
            "quotes": quotes,
            "bid_leveling": bid,
            "spec_compliance": spec,
            "validation": validation,
            "decision": decision,
            "email_drafts": drafts,
            "llm_summary": narrative,
            "steps": self.steps,
            "tool_calls": list(self.registry.call_log),
            "mode": "llm-assisted" if self.llm is not None else "deterministic (rule-based, no LLM connected)",
        }

    # -------------------------------------------------------------- validate
    def _validate(self, bid: dict, spec: dict, docs: dict[str, ExtractedDocument]) -> dict:
        checked = failed = 0
        failures: list[dict] = []
        for s in spec["suppliers"]:
            for r in s["results"]:
                ev = r.get("evidence")
                if not ev:
                    continue
                checked += 1
                ok, reason = verify_evidence(ev, docs)
                ev["verified"] = ok
                ev["verification"] = reason
                if not ok:
                    failed += 1
                    failures.append({"supplier": s["supplier"], "requirement": r["requirement_id"], "reason": reason})
                    if r["status"] != "UNKNOWN":
                        r["reason"] = f"[Downgraded – evidence failed verification: {reason}] " + r["reason"]
                        r["status"] = "UNKNOWN"
                        r["confidence"] = min(r["confidence"], 0.2)
            # recompute summary after any downgrade
            res = s["results"]
            s["summary"]["compliant"] = sum(x["status"] == "COMPLIANT" for x in res)
            s["summary"]["non_compliant"] = sum(x["status"] == "NON_COMPLIANT" for x in res)
            s["summary"]["unknown"] = sum(x["status"] == "UNKNOWN" for x in res)
            s["summary"]["critical_non_compliant"] = [x["requirement_id"] for x in res if x["critical"] and x["status"] == "NON_COMPLIANT"]
            s["summary"]["critical_unknown"] = [x["requirement_id"] for x in res if x["critical"] and x["status"] == "UNKNOWN"]
        for e in bid["suppliers"]:
            evs = [it["evidence"] for it in e["line_items"]]
            for ch in e["charges"].values():
                evs += [x for x in ch.get("evidence", []) if x]
            for ev in evs:
                checked += 1
                ok, reason = verify_evidence(ev, docs)
                ev["verified"] = ok
                ev["verification"] = reason
                if not ok:
                    failed += 1
                    failures.append({"supplier": e["supplier"], "item": ev.get("snippet", "")[:60], "reason": reason})
                    e.setdefault("risks", []).append(f"Commercial evidence failed verification: {reason}")
        bid_names = {e["supplier"] for e in bid["suppliers"]}
        spec_names = {s["supplier"] for s in spec["suppliers"]}
        consistency = []
        if bid_names != spec_names:
            consistency.append(f"Supplier sets differ between agents: {sorted(bid_names ^ spec_names)}")
        return {"evidence_checked": checked, "evidence_failed": failed, "failures": failures,
                "verification_rate": round((checked - failed) / checked, 3) if checked else 0.0,
                "consistency_issues": consistency}

    # ---------------------------------------------------------------- decide
    def _decide(self, project: dict, bid: dict, spec: dict, validation: dict) -> dict:
        base = bid["base_currency"]
        spec_by = {s["supplier"]: s for s in spec["suppliers"]}
        req_date = project.get("required_delivery_date")
        rows = []
        for e in bid["suppliers"]:
            s = spec_by.get(e["supplier"])
            reasons, issues = [], []
            crit_nc = s["summary"]["critical_non_compliant"] if s else []
            crit_unk = s["summary"]["critical_unknown"] if s else ["(no technical evaluation)"]
            minor_nc = [r["requirement_id"] for r in (s["results"] if s else []) if not r["critical"] and r["status"] == "NON_COMPLIANT"]
            minor_unk = [r["requirement_id"] for r in (s["results"] if s else []) if not r["critical"] and r["status"] == "UNKNOWN"]
            delivery_risk = _delivery_risk(e, req_date)
            if delivery_risk:
                issues.append(delivery_risk)
            if crit_nc:
                status = BLOCKED
                reasons.append(f"Fails critical requirement(s): {', '.join(crit_nc)}")
            elif crit_unk:
                status = MANUAL
                reasons.append(f"Critical requirement(s) not verified: {', '.join(crit_unk)}")
            elif not e["complete"]:
                status = PROVISIONAL
                reasons.append("Commercially incomplete: " + "; ".join(e["missing"]))
            elif e["confidence"] < 0.6:
                status = MANUAL
                reasons.append(f"Low extraction confidence ({e['confidence']:.0%}): {', '.join(e['confidence_reasons'])}")
            else:
                status = QUALIFIED
                reasons.append("Meets all critical requirements and the quotation is commercially complete")
            if not e["complete"] and status in (BLOCKED, MANUAL):
                issues.append("Also commercially incomplete: " + "; ".join(e["missing"]))
            if minor_nc:
                issues.append(f"Non-critical requirement(s) not met: {', '.join(minor_nc)}")
            if minor_unk:
                issues.append(f"Non-critical requirement(s) unverified: {', '.join(minor_unk)}")
            issues += [r for r in e.get("risks", [])]
            tech_conf = s["confidence"] if s else 0.0
            rows.append({
                "supplier": e["supplier"],
                "status": status,
                "reasons": reasons,
                "issues": issues,
                "quoted_price": e["items_subtotal"],
                "currency": e["currency"],
                "freight": _charge_view(e["charges"]["freight"]),
                "tax": _charge_view(e["charges"]["tax"]),
                "installation": _charge_view(e["charges"]["installation"]),
                "known_total": e["known_total"],
                "known_total_base": e["known_total_base"],
                "comparable_total": e["comparable_total"],
                "commercial_status": e["status"],
                "missing": e["missing"],
                "technical": s["overall"] if s else "NOT_EVALUATED",
                "technical_summary": s["summary"] if s else None,
                "commercial_confidence": e["confidence"],
                "technical_confidence": tech_conf,
                "delivery": e["terms"].get("delivery", {}).get("value"),
            })

        qualified = sorted([r for r in rows if r["status"] == QUALIFIED], key=lambda r: r["comparable_total"])
        provisional = [r for r in rows if r["status"] == PROVISIONAL]
        manual = [r for r in rows if r["status"] == MANUAL]
        blocked = [r for r in rows if r["status"] == BLOCKED]
        cheapest_any = min((r for r in rows if r["known_total_base"] is not None), key=lambda r: r["known_total_base"], default=None)

        fmt = lambda v: f"{base} {v:,.2f}"  # noqa: E731
        explanation: list[str] = []
        unresolved: list[str] = []
        winner = None
        if qualified:
            winner = qualified[0]
            cheaper_pending = [r for r in provisional + manual
                               if r["known_total_base"] is not None and r["known_total_base"] < winner["comparable_total"]]
            explanation.append(f"{winner['supplier']} is the lowest-priced supplier that is both technically compliant "
                               f"with all critical requirements and commercially complete, at {fmt(winner['comparable_total'])}.")
            if cheaper_pending:
                outcome = PROVISIONAL
                for r in cheaper_pending:
                    explanation.append(
                        f"However, {r['supplier']}'s known costs ({fmt(r['known_total_base'])}) are already lower, but its "
                        f"bid is {'incomplete' if r['status'] == PROVISIONAL else 'not fully verified'} "
                        f"({'; '.join(r['reasons'])}). The award cannot be confirmed until this is resolved.")
                    unresolved.append(f"{r['supplier']}: {'; '.join(r['reasons'])}")
            elif winner["commercial_confidence"] < 0.7 or any("reconcile" in i or "≠" in i for i in winner["issues"]):
                outcome = MANUAL
                explanation.append("The leading bid has consistency issues or low extraction confidence – a buyer must "
                                   "verify the figures before award.")
            else:
                outcome = RECOMMENDED
                explanation.append("Recommendation is subject to human approval before any purchase order is issued.")
        elif provisional:
            lead = min(provisional, key=lambda r: r["known_total_base"] if r["known_total_base"] is not None else float("inf"))
            winner = lead
            outcome = PROVISIONAL
            explanation.append(f"No supplier is both compliant and commercially complete. {lead['supplier']} is the "
                               f"leading compliant candidate but its quotation is missing information "
                               f"({'; '.join(lead['missing'])}).")
        elif manual:
            outcome = MANUAL
            explanation.append("No supplier can be recommended automatically: critical requirements could not be "
                               "verified from the documents for the remaining suppliers.")
        else:
            outcome = BLOCKED if len(rows) == 1 else NO_QUALIFIED
            explanation.append("No valid award recommendation can be made: every supplier fails at least one critical "
                               "technical requirement.")

        for r in blocked:
            if cheapest_any and r["supplier"] == cheapest_any["supplier"]:
                explanation.append(f"{r['supplier']} has the lowest price but is excluded because it fails critical "
                                   f"requirement(s) – a low price never overrides technical non-compliance.")
            else:
                explanation.append(f"{r['supplier']} is blocked: {'; '.join(r['reasons'])}.")
        for r in manual:
            if not (winner and r is winner) and not any(r["supplier"] in u for u in unresolved):
                explanation.append(f"{r['supplier']} needs manual review: {'; '.join(r['reasons'])}.")
        for r in provisional:
            if not (winner and r is winner) and not any(r["supplier"] in u for u in unresolved):
                explanation.append(f"{r['supplier']} is provisional: {'; '.join(r['reasons'])}.")
                unresolved.append(f"{r['supplier']}: {'; '.join(r['reasons'])}")
        for r in manual:
            unresolved.append(f"{r['supplier']}: {'; '.join(r['reasons'])}")
        unresolved = list(dict.fromkeys(unresolved))
        explanation = list(dict.fromkeys(explanation))
        if validation["evidence_failed"]:
            unresolved.append(f"{validation['evidence_failed']} evidence reference(s) failed verification")

        # confidence: evidence quality, not optimism
        conf_reasons = []
        if winner:
            conf = min(winner["commercial_confidence"], max(winner["technical_confidence"], 0.05))
            conf_reasons.append(f"commercial extraction {winner['commercial_confidence']:.0%}, "
                                f"technical evidence {winner['technical_confidence']:.0%}")
        else:
            conf = 0.5
            conf_reasons.append("no supplier could be recommended")
        conf *= max(0.3, validation["verification_rate"] or 0.3)
        conf_reasons.append(f"{validation['verification_rate']:.0%} of evidence references verified on cited page")
        if outcome != RECOMMENDED:
            conf = min(conf, 0.6)
            conf_reasons.append("outcome is not a confirmed recommendation")
        conf = round(min(conf, 0.95), 2)
        level = "HIGH" if conf >= 0.8 else "MEDIUM" if conf >= 0.6 else "LOW"
        needs_human = level == "LOW" or outcome != RECOMMENDED

        return {
            "outcome": outcome,
            "recommended_supplier": winner["supplier"] if winner and outcome == RECOMMENDED else None,
            "leading_candidate": winner["supplier"] if winner else None,
            "leading_total": (winner["comparable_total"] or winner["known_total_base"]) if winner else None,
            "base_currency": base,
            "explanation": explanation,
            "unresolved_issues": unresolved,
            "confidence": conf,
            "confidence_level": level,
            "confidence_reasons": conf_reasons,
            "human_verification_required": needs_human,
            "approval_required": True,
            "suppliers": rows,
            "rules_applied": [
                "Technically non-compliant suppliers are never recommended.",
                "Unknown critical requirements require manual review.",
                "Incomplete quotations are provisional; missing costs are not assumed zero.",
                "A low price does not automatically win.",
                "Final award requires human approval.",
            ],
        }


def _charge_view(ch: dict) -> dict:
    return {"status": ch["status"], "amount": ch.get("comparison_amount", ch["amount"]), "basis": ch["basis"]}


def _match_supplier(name: str, candidates: list[str]) -> Optional[str]:
    n = name.lower().strip()
    for c in candidates:
        if n == c.lower() or n in c.lower() or c.lower() in n:
            return c
    first = n.split()[0] if n.split() else n
    for c in candidates:
        if first and first in c.lower():
            return c
    return None


def _delivery_risk(e: dict, req_date: Optional[str]) -> Optional[str]:
    if not req_date:
        return None
    dp = e["terms"].get("delivery_parsed") or {}
    try:
        required = date.fromisoformat(req_date)
    except ValueError:
        return None
    if dp.get("date"):
        try:
            if date.fromisoformat(dp["date"]) > required:
                return f"Quoted delivery date {dp['date']} is after the required date {req_date}"
        except ValueError:
            pass
        return None
    if dp.get("days"):
        qd = e["terms"].get("quote_date", {}).get("value")
        try:
            start = date.fromisoformat(qd) if qd else date.today()
        except ValueError:
            start = date.today()
        eta = start + timedelta(days=dp["days"])
        if eta > required:
            return f"Lead time {dp['days']:.0f} days from {start.isoformat()} → ~{eta.isoformat()}, after required date {req_date}"
        return None
    return "Delivery date / lead time not stated – confirm it meets the required date"
