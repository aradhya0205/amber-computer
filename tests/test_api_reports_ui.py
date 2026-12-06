"""API workflow, uploads, approvals, reports, emails, MCP stdio server, UI/mobile checks."""
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from amber.api.app import app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def demo(client):
    p = client.post("/api/demo").json()
    r = client.post(f"/api/projects/{p['id']}/evaluate")
    assert r.status_code == 200
    return p["id"]


def test_create_project_validation(client):
    assert client.post("/api/projects", json={"name": "x"}).status_code == 422
    assert client.post("/api/projects", json={"name": "OK project", "required_items": [{"name": "a", "quantity": 0}]}).status_code == 422
    r = client.post("/api/projects", json={"name": "OK project", "fx_rates": {"eur": 1.1}})
    assert r.status_code == 201 and r.json()["fx_rates"] == {"EUR": 1.1}


def test_upload_validation_and_evaluate_requires_quote(client, demo_files):
    pid = client.post("/api/projects", json={"name": "Upload test"}).json()["id"]
    bad = client.post(f"/api/projects/{pid}/documents", files=[("files", ("x.exe", b"MZ", "application/octet-stream"))], data={"role": "quote"})
    assert bad.status_code == 422
    spoof = client.post(f"/api/projects/{pid}/documents", files=[("files", ("x.pdf", b"hello", "application/pdf"))], data={"role": "quote"})
    assert spoof.status_code == 422
    assert client.post(f"/api/projects/{pid}/evaluate").status_code == 422
    mixed = client.post(f"/api/projects/{pid}/documents", data={"role": "quote"}, files=[
        ("files", ("a.pdf", (demo_files / "DEMO_Quote_A_Northwind.pdf").read_bytes(), "application/pdf")),
        ("files", ("bad.docx", b"nope", "application/octet-stream"))])
    assert mixed.status_code == 201 and len(mixed.json()["accepted"]) == 1 and len(mixed.json()["rejected"]) == 1
    assert client.post(f"/api/projects/{pid}/evaluate").status_code == 200


def test_demo_workflow_results(client, demo):
    r = client.get(f"/api/projects/{demo}/results").json()
    assert r["decision"]["outcome"].startswith("PROVISIONAL")
    assert r["mode"].startswith("deterministic")
    ext = client.get(f"/api/projects/{demo}/extraction").json()
    assert len(ext["quotes"]) == 4 and len(ext["requirements"]) == 8


def test_requirement_review_changes_outcome(client):
    p = client.post("/api/demo").json()
    reqs = client.get(f"/api/projects/{p['id']}/extraction").json()["requirements"]
    # make TS-02 (UL 1778) and TS-04 (runtime) non-critical -> Delta Ridge no longer needs manual review
    for r in reqs:
        if r["id"] in ("TS-02", "TS-04"):
            r["critical"] = False
    assert client.put(f"/api/projects/{p['id']}/requirements", json=reqs).json()["saved"] == 8
    d = client.post(f"/api/projects/{p['id']}/evaluate").json()["decision"]
    delta = next(s for s in d["suppliers"] if s["supplier"].startswith("Delta"))
    assert delta["status"] == "QUALIFIED"
    assert d["outcome"].startswith("PROVISIONAL")  # Bluegate still cheaper but missing freight


@pytest.mark.parametrize("kind", ["comparison", "technical", "commercial", "recommendation", "evidence", "full"])
def test_reports(client, demo, kind):
    pdf = client.get(f"/api/projects/{demo}/reports/{kind}.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    x = client.get(f"/api/projects/{demo}/reports/{kind}.xlsx")
    assert x.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames
    if kind == "full":
        assert {"Recommendation", "Supplier Comparison", "Technical Compliance", "Evidence", "Audit Trail"} <= set(wb.sheetnames)


def test_unknown_report_404(client, demo):
    assert client.get(f"/api/projects/{demo}/reports/bogus.pdf").status_code == 404


def test_emails_drafts_editable_never_sent(client, demo):
    data = client.get(f"/api/projects/{demo}/emails").json()
    assert data["emails"] and all(e["status"] == "draft" for e in data["emails"])
    eid = data["emails"][0]["id"]
    upd = client.put(f"/api/emails/{eid}", json={"body": "edited", "status": "reviewed"}).json()
    assert upd["body"] == "edited" and upd["status"] == "reviewed"
    assert client.put(f"/api/emails/{eid}", json={"status": "sent"}).status_code == 422  # no 'sent' state exists
    new = client.post(f"/api/projects/{demo}/emails", json={"type": "delivery_confirmation", "supplier": "Northwind Power Systems (DEMO)"})
    assert new.status_code == 201 and "confirm" in new.json()["body"].lower()
    award = client.post(f"/api/projects/{demo}/emails", json={"type": "award_recommendation"})
    assert award.status_code == 409  # not RECOMMENDED -> insufficient evidence


def test_approval_rules(client, demo):
    r = client.post(f"/api/projects/{demo}/approval", json={"decision": "approve", "approver": "Pat Buyer"})
    assert r.status_code == 409
    r = client.post(f"/api/projects/{demo}/approval", json={"decision": "approve", "approver": "Pat Buyer",
                                                           "override_reason": "Freight confirmed by phone; written quote to follow"})
    assert r.status_code == 200
    audit = client.get(f"/api/audit?project_id={demo}").json()
    assert any(a["action"] == "human_approve" for a in audit)
    assert client.get(f"/api/projects/{demo}").json()["status"] == "approved"


def test_cannot_approve_when_no_qualified(client):
    from conftest import doc_from_text  # noqa
    pid = client.post("/api/projects", json={"name": "Blocked", "manual_requirements": [{"text": "Rated capacity minimum 500 kVA", "critical": True}]}).json()["id"]
    txt = b"Supplier: Solo\nIncoterms: DDP\nTaxes included\n4 x UPS 450 kVA @ $1,000.00\nRated capacity: 450 kVA\n"
    client.post(f"/api/projects/{pid}/documents", files=[("files", ("q.txt", txt, "text/plain"))], data={"role": "quote"})
    d = client.post(f"/api/projects/{pid}/evaluate").json()["decision"]
    assert d["outcome"] == "BLOCKED – TECHNICAL NON-COMPLIANCE"
    r = client.post(f"/api/projects/{pid}/approval", json={"decision": "approve", "approver": "Pat", "override_reason": "x" * 30})
    assert r.status_code == 409


def test_dashboard_and_history(client, demo):
    d = client.get("/api/dashboard").json()
    assert d["total_projects"] >= 1 and "pending_approvals" in d
    assert any(h["project_id"] == demo for h in client.get("/api/history").json())


def test_mcp_stdio_server():
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "extract_document", "arguments": {"path": str(ROOT / "sample_data" / "DEMO_Quote_C_Cobalt.pdf")}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 5, "method": "bogus/method"},
    ]
    out = subprocess.run([sys.executable, "-m", "amber.mcp_tools.server"], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                         capture_output=True, text=True, cwd=ROOT, timeout=60)
    resp = {r["id"]: r for r in map(json.loads, out.stdout.strip().splitlines())}
    assert resp[1]["result"]["serverInfo"]["name"] == "amber-procurement"
    names = {t["name"] for t in resp[2]["result"]["tools"]}
    assert {"bid_leveling_evaluate", "spec_compliance_evaluate", "verify_evidence"} <= names
    assert resp[3]["result"]["isError"] is False and resp[3]["result"]["structuredContent"]["name"] == "DEMO_Quote_C_Cobalt.pdf"
    assert resp[4]["result"]["isError"] is True
    assert resp[5]["error"]["code"] == -32601


# ------------------------------------------------------------- UI / mobile
WEB = ROOT / "web"


def test_index_served_with_mobile_meta(client):
    html = client.get("/").text
    assert 'name="viewport"' in html and "width=device-width" in html
    assert 'rel="manifest"' in html and "apple-touch-icon" in html
    assert 'class="bottom-nav"' in html and 'id="menuBtn"' in html and "aria-label" in html


def test_pwa_assets(client):
    m = client.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone" and {i["sizes"] for i in m["icons"]} == {"192x192", "512x512"}
    assert client.get("/sw.js").status_code == 200
    for i in m["icons"]:
        assert client.get(i["src"]).status_code == 200


def test_css_responsive_rules():
    css = (WEB / "styles.css").read_text(encoding="utf-8")
    assert "@media (min-width: 1024px)" in css            # desktop sidebar layout
    assert ".table-wrap" in css and "overflow-x: auto" in css  # tables scroll on phones
    assert "overflow-x: hidden" in css                      # no page-level horizontal overflow
    assert "min-height: 44px" in css                        # touch-friendly targets
    assert "font-size: 16px" in css                         # prevents iOS input zoom
    assert ".only-narrow" in css and ".supplier-cards" in css  # card view for comparison on mobile
    widths = [int(w) for w in re.findall(r"(?<![-\w])width:\s*(\d+)px", css)]
    assert all(w <= 400 for w in widths), widths            # no fixed wide elements


def test_js_syntax_and_escaping():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert "function esc(" in js
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", str(WEB / "app.js")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
