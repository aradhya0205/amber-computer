"""FastAPI backend + static PWA frontend for AMBER."""
from __future__ import annotations

import json
import logging
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import APP_NAME, __version__, db
from ..agents.conductor import RECOMMENDED, Conductor
from ..agents.emails import EMAIL_TYPES, generate_for
from ..agents.llm import get_llm, llm_status
from ..config import ROOT, settings
from ..documents.extract import ExtractedDocument, extract_document, ocr_available
from ..documents.validation import UploadError, storage_name, validate_upload
from ..parsing.quote_parser import parse_quote
from ..parsing.spec_parser import extract_requirements, requirement_from_manual
from ..reports.generate import KINDS, generate_pdf, generate_xlsx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("amber.api")

WEB = ROOT / "web"
SAMPLE = ROOT / "sample_data"
PREFS_PATH = lambda: settings.data_dir / "preferences.json"  # noqa: E731
ROLES = {"quote", "specification", "datasheet"}
MAX_FILES_PER_UPLOAD = 20

@asynccontextmanager
async def lifespan(_app):
    settings.ensure_dirs()
    db.init()
    yield


app = FastAPI(title=APP_NAME, version=__version__, lifespan=lifespan)


@app.exception_handler(Exception)
async def _unhandled(request, exc):  # pragma: no cover - safety net
    log.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"Internal error: {type(exc).__name__}. See server log."})


# ------------------------------------------------------------------ models
class RequiredItem(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: float = Field(gt=0)
    unit: str = "EA"


class ManualRequirement(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    value: Optional[str] = None
    unit: Optional[str] = None
    operator: Optional[str] = None
    critical: Optional[bool] = True
    parameter: Optional[str] = None


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field("", max_length=5000)
    base_currency: str = Field("USD", min_length=3, max_length=3)
    fx_rates: dict[str, float] = {}
    include_tax: bool = True
    requires_installation: bool = False
    required_delivery_date: Optional[str] = None
    delivery_location: Optional[str] = None
    required_items: list[RequiredItem] = []
    manual_requirements: list[ManualRequirement] = []
    date_format: str = Field("dmy", pattern="^(dmy|mdy)$")


class DocPatch(BaseModel):
    role: Optional[str] = None
    supplier: Optional[str] = None
    currency: Optional[str] = None


class EmailPatch(BaseModel):
    to: Optional[str] = None
    subject: Optional[str] = None
    body: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(draft|reviewed|ready_to_send|discarded)$")


class EmailRequest(BaseModel):
    type: str
    supplier: Optional[str] = None


class ApprovalIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject|request_information)$")
    approver: str = Field(min_length=2, max_length=120)
    comment: str = Field("", max_length=2000)
    override_reason: Optional[str] = Field(None, max_length=2000)


# ------------------------------------------------------------------ helpers
def _project_or_404(pid: str) -> dict:
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Project not found")
    return p


def _prefs() -> dict:
    defaults = {"default_currency": "USD", "include_tax": True, "date_format": "dmy", "requires_installation": False}
    try:
        return {**defaults, **json.loads(PREFS_PATH().read_text(encoding="utf-8"))}
    except (FileNotFoundError, json.JSONDecodeError):
        return defaults


def _doc_summary(d: dict) -> dict:
    return {k: d[k] for k in ("id", "name", "role", "supplier", "currency", "size", "warnings", "created")}


def _ingest(pid: str, filename: str, content: bytes, role: str, supplier: Optional[str], currency: Optional[str]) -> dict:
    if role not in ROLES:
        raise UploadError(f"Invalid document role '{role}'")
    v = validate_upload(filename, content)
    folder = settings.upload_dir / pid
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / storage_name(v)
    path.write_bytes(content)
    try:
        ext = extract_document(path, v.safe_name)
    except ValueError as exc:
        path.unlink(missing_ok=True)
        raise UploadError(str(exc))
    return db.add_document(pid, v.safe_name, role, supplier or None, (currency or "").upper() or None, str(path),
                           v.size, ext.to_dict(), ext.warnings)


# ------------------------------------------------------------------- system
@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__}


@app.get("/api/status")
def status():
    return {"app": APP_NAME, "version": __version__, "llm": llm_status(), "ocr_available": ocr_available(),
            "max_upload_mb": settings.max_upload_mb, "mcp": {
                "in_process": True, "stdio_server": "python -m amber.mcp_tools.server",
                "note": "Agents are invoked through an MCP-compatible tool registry; the same tools are served over stdio."}}


@app.get("/api/settings")
def get_settings():
    return {"preferences": _prefs(), "llm": llm_status(), "ocr_available": ocr_available(),
            "max_upload_mb": settings.max_upload_mb, "data_dir": str(settings.data_dir),
            "configuration_note": "API keys are configured only through environment variables / .env – never via the UI."}


@app.put("/api/settings")
def put_settings(prefs: dict):
    allowed = {"default_currency", "include_tax", "date_format", "requires_installation"}
    clean = {k: v for k, v in prefs.items() if k in allowed}
    if "date_format" in clean and clean["date_format"] not in ("dmy", "mdy"):
        raise HTTPException(422, "date_format must be dmy or mdy")
    merged = {**_prefs(), **clean}
    PREFS_PATH().write_text(json.dumps(merged, indent=2), encoding="utf-8")
    db.audit(None, "settings_updated", clean, "user")
    return merged


@app.get("/api/dashboard")
def dashboard():
    projects = db.list_projects()
    statuses = [p["status"] for p in projects]
    return {
        "total_projects": len(projects),
        "active_evaluations": sum(s in ("draft", "needs_information", "manual_review") for s in statuses),
        "completed_evaluations": sum(s in ("approved", "rejected", "no_award") for s in statuses),
        "pending_approvals": sum(s in ("pending_approval", "manual_review") for s in statuses),
        "recent_activity": db.list_audit(limit=15),
        "projects": [{"id": p["id"], "name": p["name"], "status": p["status"], "updated": p["updated"]} for p in projects[:8]],
    }


# ----------------------------------------------------------------- projects
@app.get("/api/projects")
def list_projects():
    out = []
    for p in db.list_projects():
        run = db.latest_run(p["id"])
        out.append({"id": p["id"], "name": p["name"], "status": p["status"], "updated": p["updated"], "created": p["created"],
                    "outcome": run["outcome"] if run else None, "documents": len(db.list_documents(p["id"]))})
    return out


@app.post("/api/projects", status_code=201)
def create_project(body: ProjectIn):
    data = body.model_dump()
    data["base_currency"] = data["base_currency"].upper()
    data["fx_rates"] = {k.upper(): v for k, v in data["fx_rates"].items() if v and v > 0}
    return db.create_project(data)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    p = _project_or_404(pid)
    p["documents"] = [_doc_summary(d) for d in db.list_documents(pid)]
    p["approvals"] = db.list_approvals(pid)
    run = db.latest_run(pid)
    p["latest_run"] = {"id": run["id"], "created": run["created"], "outcome": run["outcome"]} if run else None
    return p


@app.put("/api/projects/{pid}")
def update_project(pid: str, body: ProjectIn):
    old = _project_or_404(pid)
    data = body.model_dump()
    data["base_currency"] = data["base_currency"].upper()
    data["fx_rates"] = {k.upper(): v for k, v in data["fx_rates"].items() if v and v > 0}
    if old.get("requirements_override"):
        data["requirements_override"] = old["requirements_override"]
    db.audit(pid, "project_updated", {"name": data["name"]}, "user")
    return db.update_project(pid, data)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    _project_or_404(pid)
    db.delete_project(pid)
    shutil.rmtree(settings.upload_dir / pid, ignore_errors=True)
    return {"deleted": pid}


# ---------------------------------------------------------------- documents
@app.post("/api/projects/{pid}/documents", status_code=201)
async def upload_documents(pid: str, files: list[UploadFile] = File(...), role: str = Form("quote"),
                           supplier: str = Form(""), currency: str = Form("")):
    _project_or_404(pid)
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(413, f"At most {MAX_FILES_PER_UPLOAD} files per upload")
    accepted, rejected = [], []
    limit = int(settings.max_upload_mb * 1024 * 1024) + 1
    for f in files:
        content = await f.read(limit)
        try:
            doc = _ingest(pid, f.filename or "", content, role, supplier if len(files) == 1 else "", currency)
            accepted.append(_doc_summary(doc))
        except UploadError as exc:
            rejected.append({"name": f.filename, "error": str(exc)})
    if not accepted and rejected:
        raise HTTPException(422, {"message": "No files accepted", "rejected": rejected})
    return {"accepted": accepted, "rejected": rejected}


@app.get("/api/projects/{pid}/documents")
def project_documents(pid: str):
    _project_or_404(pid)
    return [_doc_summary(d) for d in db.list_documents(pid)]


@app.get("/api/documents/{did}")
def get_document(did: str):
    d = db.get_document(did)
    if not d:
        raise HTTPException(404, "Document not found")
    d.pop("stored_path", None)
    return d


@app.patch("/api/documents/{did}")
def patch_document(did: str, body: DocPatch):
    d = db.get_document(did, False)
    if not d:
        raise HTTPException(404, "Document not found")
    if body.role is not None and body.role not in ROLES:
        raise HTTPException(422, f"role must be one of {sorted(ROLES)}")
    db.update_document(did, body.role, body.supplier, body.currency.upper() if body.currency else body.currency)
    db.audit(d["project_id"], "document_updated", body.model_dump(exclude_none=True), "user")
    return _doc_summary(db.get_document(did, False))


@app.delete("/api/documents/{did}")
def delete_document(did: str):
    d = db.delete_document(did)
    if not d:
        raise HTTPException(404, "Document not found")
    try:
        p = Path(d["stored_path"]).resolve()
        if settings.upload_dir.resolve() in p.parents:
            p.unlink(missing_ok=True)
    except OSError:
        pass
    return {"deleted": did}


# ------------------------------------------------------ extraction review
@app.get("/api/projects/{pid}/extraction")
def extraction_preview(pid: str):
    """Document-intelligence review: what was extracted, before running agents."""
    p = _project_or_404(pid)
    quotes, reqs, docs = [], [], []
    for d in db.list_documents(pid, with_extracted=True):
        ext = ExtractedDocument.from_dict(d["extracted"])
        docs.append({"id": d["id"], "name": d["name"], "role": d["role"], "pages": len(ext.pages),
                     "unreadable_pages": [pg.page for pg in ext.pages if not pg.readable], "ocr_used": ext.ocr_used,
                     "warnings": ext.warnings, "page_reference_mode": ext.page_reference_mode})
        if d["role"] == "quote":
            q = parse_quote(ext, d["supplier"], d["currency"], p.get("date_format", "dmy"))
            quotes.append({"document_id": d["id"], "document": d["name"], "supplier": q["supplier"], "currency": q["currency"],
                           "incoterm": q["incoterm"], "line_items": q["line_items"], "terms": q["terms"],
                           "exclusions": q["exclusions"], "stated_totals": q["stated_totals"], "warnings": q["warnings"],
                           "charges": {k: [{"status": m["status"], "amount": m["amount"], "rate": m["rate"], "evidence": m["evidence"]}
                                           for m in v] for k, v in q["charge_mentions"].items()}})
        elif d["role"] == "specification":
            reqs += extract_requirements(ext)
    for i, m in enumerate(p.get("manual_requirements") or [], start=1):
        if m.get("text"):
            reqs.append(requirement_from_manual(m, i))
    return {"documents": docs, "quotes": quotes, "requirements": p.get("requirements_override") or reqs,
            "requirements_source": "user-reviewed" if p.get("requirements_override") else "extracted"}


@app.put("/api/projects/{pid}/requirements")
def save_requirements(pid: str, reqs: list[dict]):
    p = _project_or_404(pid)
    clean = []
    for i, r in enumerate(reqs, start=1):
        if not r.get("text"):
            continue
        if r.get("_reparse"):
            nr = requirement_from_manual({k: r.get(k) for k in ("text", "value", "unit", "operator", "critical", "id")}, i)
        else:
            nr = dict(r)
        nr["critical"] = bool(r.get("critical"))
        nr["user_reviewed"] = True
        clean.append(nr)
    p["requirements_override"] = clean
    db.update_project(pid, {k: v for k, v in p.items() if k not in ("id", "status", "created", "updated")})
    db.audit(pid, "requirements_reviewed", {"count": len(clean)}, "user")
    return {"saved": len(clean)}


@app.delete("/api/projects/{pid}/requirements")
def reset_requirements(pid: str):
    p = _project_or_404(pid)
    p.pop("requirements_override", None)
    db.update_project(pid, {k: v for k, v in p.items() if k not in ("id", "status", "created", "updated")})
    db.audit(pid, "requirements_reset", None, "user")
    return {"reset": True}


# ---------------------------------------------------------------- evaluate
OUTCOME_STATUS = {
    "RECOMMENDED": "pending_approval",
    "PROVISIONAL – ADDITIONAL INFORMATION REQUIRED": "needs_information",
    "MANUAL REVIEW REQUIRED": "manual_review",
    "BLOCKED – TECHNICAL NON-COMPLIANCE": "no_award",
    "NO QUALIFIED SUPPLIER": "no_award",
}


@app.post("/api/projects/{pid}/evaluate")
def evaluate(pid: str):
    p = _project_or_404(pid)
    docs = db.list_documents(pid, with_extracted=True)
    if not any(d["role"] == "quote" for d in docs):
        raise HTTPException(422, "Upload at least one supplier quotation before running the agents.")
    has_reqs = any(d["role"] == "specification" for d in docs) or p.get("manual_requirements") or p.get("requirements_override")
    payload = [{"name": d["name"], "role": d["role"], "supplier": d["supplier"], "currency": d["currency"],
                "extracted": d["extracted"]} for d in docs]
    db.audit(pid, "evaluation_started", {"documents": len(docs)}, "user")
    try:
        result = Conductor(llm=get_llm()).run(p, payload)
    except Exception as exc:
        db.audit(pid, "evaluation_failed", str(exc))
        log.exception("Evaluation failed")
        raise HTTPException(422, f"Evaluation failed: {exc}")
    if not has_reqs:
        result["decision"]["unresolved_issues"].insert(0, "No technical specification or requirements were provided – "
                                                          "technical compliance could not be assessed.")
    rid = db.save_run(pid, result)
    db.set_status(pid, OUTCOME_STATUS.get(result["decision"]["outcome"], "manual_review"))
    db.audit(pid, "evaluation_completed", {"run": rid, "outcome": result["decision"]["outcome"],
                                           "leading": result["decision"]["leading_candidate"],
                                           "tool_calls": len(result["tool_calls"])}, "conductor")
    return {"run_id": rid, **result}


@app.get("/api/projects/{pid}/results")
def results(pid: str):
    _project_or_404(pid)
    run = db.latest_run(pid)
    if not run:
        raise HTTPException(404, "No evaluation has been run for this project yet")
    return {"run_id": run["id"], "created": run["created"], **run["result"]}


# ------------------------------------------------------------------ emails
@app.get("/api/projects/{pid}/emails")
def list_emails(pid: str):
    _project_or_404(pid)
    run = db.latest_run(pid)
    return {"types": EMAIL_TYPES, "emails": db.list_emails(pid, run["id"] if run else None)}


@app.post("/api/projects/{pid}/emails", status_code=201)
def create_email(pid: str, body: EmailRequest):
    p = _project_or_404(pid)
    run = db.latest_run(pid)
    if not run:
        raise HTTPException(422, "Run the evaluation first")
    if body.type not in EMAIL_TYPES:
        raise HTTPException(422, f"type must be one of {sorted(EMAIL_TYPES)}")
    res = run["result"]
    if body.type == "award_recommendation":
        if res["decision"]["outcome"] != RECOMMENDED:
            raise HTTPException(409, "An award recommendation can only be prepared when the outcome is RECOMMENDED "
                                     "(sufficient evidence). Resolve the open issues first.")
        draft = generate_for("award_recommendation", p, {}, None, res["decision"])
    else:
        e = next((x for x in res["bid_leveling"]["suppliers"] if x["supplier"] == body.supplier), None)
        if not e:
            raise HTTPException(404, "Supplier not found in latest evaluation")
        s = next((x for x in res["spec_compliance"]["suppliers"] if x["supplier"] == body.supplier), None)
        draft = generate_for(body.type, p, e, s, res["decision"])
    saved = db.add_email(pid, run["id"], draft)
    db.audit(pid, "email_draft_created", {"type": body.type, "supplier": body.supplier}, "user")
    return saved


@app.put("/api/emails/{eid}")
def put_email(eid: str, body: EmailPatch):
    e = db.update_email(eid, body.model_dump(exclude_none=True))
    if not e:
        raise HTTPException(404, "Email not found")
    return e


# --------------------------------------------------------------- approvals
@app.post("/api/projects/{pid}/approval")
def approve(pid: str, body: ApprovalIn):
    _project_or_404(pid)
    run = db.latest_run(pid)
    if not run:
        raise HTTPException(422, "No evaluation to approve")
    outcome = run["outcome"]
    if body.decision == "approve":
        if outcome in ("BLOCKED – TECHNICAL NON-COMPLIANCE", "NO QUALIFIED SUPPLIER"):
            raise HTTPException(409, "Cannot approve: no supplier qualifies. Request revised quotations instead.")
        if outcome != RECOMMENDED and not (body.override_reason and len(body.override_reason.strip()) >= 20):
            raise HTTPException(409, f"Outcome is '{outcome}'. Approving requires an override justification "
                                     f"(at least 20 characters) which is recorded in the audit trail.")
    a = db.add_approval(pid, run["id"], body.decision, body.approver,
                        body.comment + (f" | OVERRIDE: {body.override_reason}" if body.override_reason else ""))
    db.set_status(pid, {"approve": "approved", "reject": "rejected", "request_information": "needs_information"}[body.decision])
    return {**a, "note": "Approval recorded. AMBER does not issue purchase orders or send emails – "
                         "proceed through your normal procurement system."}


# ----------------------------------------------------------------- reports
@app.get("/api/projects/{pid}/reports/{kind}.{fmt}")
def report(pid: str, kind: str, fmt: str):
    p = _project_or_404(pid)
    if kind not in KINDS or fmt not in ("pdf", "xlsx"):
        raise HTTPException(404, "Unknown report")
    run = db.latest_run(pid)
    if not run:
        raise HTTPException(422, "Run the evaluation first")
    args = (run["result"], p, kind, db.list_approvals(pid), db.list_audit(pid, 500))
    data = generate_pdf(*args) if fmt == "pdf" else generate_xlsx(*args)
    db.audit(pid, "report_downloaded", {"kind": kind, "format": fmt}, "user")
    safe = "".join(ch if ch.isalnum() else "_" for ch in p["name"])[:40]
    media = "application/pdf" if fmt == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="AMBER_{safe}_{kind}.{fmt}"'})


@app.get("/api/history")
def history():
    out = []
    for r in db.list_runs():
        p = db.get_project(r["project_id"])
        if p:
            out.append({**r, "project_name": p["name"], "project_status": p["status"]})
    return out


@app.get("/api/audit")
def audit(project_id: Optional[str] = None):
    return db.list_audit(project_id, 300)


@app.get("/api/mcp/tools")
def mcp_tools():
    from ..mcp_tools.registry import build_registry
    return {"tools": build_registry().list_tools()}


# -------------------------------------------------------------------- demo
@app.post("/api/demo", status_code=201)
def load_demo():
    """Create the fictional demonstration project from sample_data/."""
    cfg_path = SAMPLE / "demo_project.json"
    if not cfg_path.exists():
        raise HTTPException(500, "Demo data missing – run: python scripts/generate_sample_data.py")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    docs = cfg.pop("documents")
    cfg.pop("fx_note", None)
    proj = db.create_project(ProjectIn(**cfg).model_dump())
    for d in docs:
        _ingest(proj["id"], d["file"], (SAMPLE / d["file"]).read_bytes(), d["role"], d.get("supplier"), d.get("currency"))
    db.audit(proj["id"], "demo_loaded", {"note": "Fictional demonstration data"}, "user")
    return get_project(proj["id"])


# ------------------------------------------------------------------ static
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(WEB / "icons" / "icon-192.png", media_type="image/png")


@app.get("/sw.js", include_in_schema=False)
def sw():
    return FileResponse(WEB / "sw.js", media_type="application/javascript", headers={"Service-Worker-Allowed": "/"})


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(WEB / "manifest.webmanifest", media_type="application/manifest+json")


app.mount("/static", StaticFiles(directory=WEB), name="static")
