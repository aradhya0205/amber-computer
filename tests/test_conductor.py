"""Conductor orchestration, decision rules, evidence validation, confidence."""
import copy
import json

import pytest

from amber.agents.conductor import BLOCKED, MANUAL, NO_QUALIFIED, PROVISIONAL, RECOMMENDED, Conductor
from amber.documents.extract import extract_document
from amber.parsing.evidence import verify_evidence
from conftest import doc_from_text

SPEC = "REQ-1 Rated capacity shall be minimum 500 kVA (critical)\nREQ-2 Equipment shall be UL 1778 listed (critical)"


def qdoc(name, supplier, price, cap, extra="", ul="UL 1778 listed"):
    text = (f"Supplier: {supplier}\nCurrency: USD\nIncoterms: DDP site\nTaxes: included\n{extra}\n"
            f"Rated capacity: {cap} kVA\n{ul}\nLead time: 4 weeks")
    table = [["Description", "Qty", "Unit Price", "Total"], ["UPS", "1", f"${price:,.2f}", f"${price:,.2f}"]]
    return {"name": name, "role": "quote", "extracted": doc_from_text(name, [text], [[table]]).to_dict()}


def spec_doc():
    return {"name": "spec.txt", "role": "specification", "extracted": doc_from_text("spec.txt", [SPEC]).to_dict()}


PROJECT = {"name": "Test", "base_currency": "USD", "include_tax": True}


def run(docs, project=PROJECT):
    return Conductor().run(project, docs)


def test_recommended_when_cheapest_complete_and_compliant():
    r = run([spec_doc(), qdoc("a.txt", "Alpha", 1000, 500), qdoc("b.txt", "Beta", 1200, 500)])
    d = r["decision"]
    assert d["outcome"] == RECOMMENDED and d["recommended_supplier"] == "Alpha"
    assert d["approval_required"] is True
    assert any(e["type"] == "award_recommendation" for e in r["email_drafts"])


def test_cheapest_noncompliant_never_wins():
    r = run([spec_doc(), qdoc("a.txt", "Alpha", 800, 450), qdoc("b.txt", "Beta", 1200, 500)])
    d = r["decision"]
    assert d["recommended_supplier"] == "Beta"
    alpha = next(s for s in d["suppliers"] if s["supplier"] == "Alpha")
    assert alpha["status"] == BLOCKED
    assert any("lowest price but is excluded" in x for x in d["explanation"])


def test_all_noncompliant_no_qualified_supplier():
    d = run([spec_doc(), qdoc("a.txt", "Alpha", 800, 450), qdoc("b.txt", "Beta", 900, 400)])["decision"]
    assert d["outcome"] == NO_QUALIFIED and d["recommended_supplier"] is None
    assert not any("award" in x.lower() and "recommend" in x.lower() and "cannot" not in x.lower() for x in d["explanation"] if "No valid" not in x)


def test_single_blocked_supplier_outcome_blocked():
    assert run([spec_doc(), qdoc("a.txt", "Alpha", 800, 450)])["decision"]["outcome"] == BLOCKED


def test_unknown_critical_requires_manual_review():
    d = run([spec_doc(), qdoc("a.txt", "Alpha", 800, 500, ul="Standards: IEC 62040-1")])["decision"]
    assert d["outcome"] == MANUAL and d["suppliers"][0]["status"] == MANUAL


def test_incomplete_only_is_provisional():
    doc = qdoc("a.txt", "Alpha", 800, 500)
    ext = doc["extracted"]
    ext["pages"][0]["text"] = ext["pages"][0]["text"].replace("Incoterms: DDP site", "Incoterms: EXW")
    d = run([spec_doc(), doc])["decision"]
    assert d["outcome"] == PROVISIONAL and d["recommended_supplier"] is None
    assert d["leading_candidate"] == "Alpha"


def test_cheaper_incomplete_makes_award_provisional():
    b = qdoc("b.txt", "Beta", 700, 500)
    b["extracted"]["pages"][0]["text"] = b["extracted"]["pages"][0]["text"].replace("Incoterms: DDP site", "Incoterms: EXW")
    d = run([spec_doc(), qdoc("a.txt", "Alpha", 1000, 500), b])["decision"]
    assert d["outcome"] == PROVISIONAL and d["leading_candidate"] == "Alpha" and d["recommended_supplier"] is None


def test_agents_called_through_mcp_tools():
    r = run([spec_doc(), qdoc("a.txt", "Alpha", 1000, 500)])
    tools = [c["tool"] for c in r["tool_calls"]]
    assert "bid_leveling_evaluate" in tools and "spec_compliance_evaluate" in tools
    assert all(c["ok"] for c in r["tool_calls"])
    assert [s["status"] for s in r["steps"]] == ["completed"] * len(r["steps"])


def test_evidence_verified_and_tampering_downgraded(monkeypatch):
    from amber.agents import spec_compliance
    real = spec_compliance.run

    def tampered(*a, **k):
        out = real(*a, **k)
        for s in out["suppliers"]:
            for x in s["results"]:
                if x["evidence"]:
                    x["evidence"]["snippet"] = "Rated capacity: 999 kVA (fabricated)"
        return out
    monkeypatch.setattr(spec_compliance, "run", tampered)
    r = run([spec_doc(), qdoc("a.txt", "Alpha", 1000, 500)])
    assert r["validation"]["evidence_failed"] >= 1
    res = r["spec_compliance"]["suppliers"][0]["results"]
    assert all(x["status"] == "UNKNOWN" for x in res if x["evidence"])
    assert r["decision"]["outcome"] != RECOMMENDED


def test_verify_evidence_wrong_page(demo_files):
    d = extract_document(demo_files / "DEMO_Quote_A_Northwind.pdf")
    ok, reason = verify_evidence({"doc": d.name, "page": 1, "snippet": "Certification: UL 1778 listed, cULus"}, {d.name: d})
    assert not ok and "page 2" in reason
    ok, _ = verify_evidence({"doc": d.name, "page": 2, "snippet": "Certification: UL 1778 listed, cULus"}, {d.name: d})
    assert ok
    ok, reason = verify_evidence({"doc": d.name, "page": 9, "snippet": "x"}, {d.name: d})
    assert not ok and "does not exist" in reason


def test_confidence_never_100_and_reflects_issues():
    r = run([spec_doc(), qdoc("a.txt", "Alpha", 1000, 500)])
    assert r["decision"]["confidence"] <= 0.95
    for e in r["bid_leveling"]["suppliers"]:
        assert e["confidence"] <= 0.95
    r2 = run([spec_doc(), qdoc("a.txt", "Alpha", 800, 500, ul="Standards: IEC 62040-1")])
    assert r2["decision"]["confidence"] <= 0.6 and r2["decision"]["human_verification_required"]


def test_confidence_lowered_by_ambiguous_date():
    from amber.agents.bid_leveling import evaluate_quote
    from amber.parsing.quote_parser import parse_quote
    t = [["Description", "Qty", "Unit Price", "Total"], ["UPS", "1", "$1,000.00", "$1,000.00"]]
    clear = parse_quote(doc_from_text("a", ["Supplier: A\nDate: 2026-11-14\nIncoterms: DDP"], [[t]]))
    amb = parse_quote(doc_from_text("b", ["Supplier: A\nDate: 03/04/2026\nIncoterms: DDP"], [[t]]))
    assert evaluate_quote(amb, PROJECT)["confidence"] < evaluate_quote(clear, PROJECT)["confidence"]


def test_demo_end_to_end(demo_files):
    proj = json.loads((demo_files / "demo_project.json").read_text())
    docs = [{"name": d["file"], "role": d["role"], "extracted": extract_document(demo_files / d["file"]).to_dict()} for d in proj["documents"]]
    r = Conductor().run(proj, docs)
    d = r["decision"]
    by = {s["supplier"]: s["status"] for s in d["suppliers"]}
    assert d["outcome"] == PROVISIONAL
    assert d["leading_candidate"] == "Northwind Power Systems (DEMO)"
    assert by["Cobalt Critical Power (DEMO)"] == BLOCKED
    assert by["Delta Ridge Industrial GmbH (DEMO)"] == MANUAL
    assert by["Bluegate Electrical Supply (DEMO)"] == PROVISIONAL
    assert r["validation"]["evidence_failed"] == 0
    types = {(e["supplier"], e["type"]) for e in r["email_drafts"]}
    assert ("Bluegate Electrical Supply (DEMO)", "missing_freight") in types
    assert ("Delta Ridge Industrial GmbH (DEMO)", "technical_clarification") in types
    assert not any(e["type"] == "award_recommendation" for e in r["email_drafts"])
