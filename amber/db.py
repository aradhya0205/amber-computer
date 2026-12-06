"""SQLite persistence (projects, documents, evaluation runs, emails,
approvals, audit log). Uses the standard library only; the schema is plain
SQL so it can be ported to PostgreSQL later."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft', created REAL, updated REAL
);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT NOT NULL, role TEXT NOT NULL,
  supplier TEXT, currency TEXT, stored_path TEXT NOT NULL, size INTEGER, extracted TEXT, warnings TEXT,
  created REAL, FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, result TEXT NOT NULL, outcome TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS emails (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, run_id TEXT, data TEXT NOT NULL, updated REAL
);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, run_id TEXT NOT NULL, decision TEXT NOT NULL,
  approver TEXT NOT NULL, comment TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, actor TEXT, action TEXT, detail TEXT, created REAL
);
"""


def _path() -> Path:
    settings.ensure_dirs()
    return settings.db_path


@contextmanager
def conn() -> Iterator[sqlite3.Connection]:
    c = sqlite3.connect(_path())
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init() -> None:
    with conn() as c:
        c.executescript(SCHEMA)


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def audit(project_id: Optional[str], action: str, detail: Any = None, actor: str = "system") -> None:
    with conn() as c:
        c.execute("INSERT INTO audit(project_id, actor, action, detail, created) VALUES (?,?,?,?,?)",
                  (project_id, actor, action, json.dumps(detail, default=str) if detail is not None else None, time.time()))


# -------------------------------------------------------------- projects
def create_project(data: dict) -> dict:
    pid = new_id()
    now = time.time()
    with conn() as c:
        c.execute("INSERT INTO projects VALUES (?,?,?,?,?,?)", (pid, data["name"], json.dumps(data), "draft", now, now))
    audit(pid, "project_created", {"name": data["name"]}, data.get("created_by", "user"))
    return get_project(pid)


def update_project(pid: str, data: dict, status: Optional[str] = None) -> dict:
    with conn() as c:
        if status:
            c.execute("UPDATE projects SET data=?, name=?, status=?, updated=? WHERE id=?",
                      (json.dumps(data), data["name"], status, time.time(), pid))
        else:
            c.execute("UPDATE projects SET data=?, name=?, updated=? WHERE id=?", (json.dumps(data), data["name"], time.time(), pid))
    return get_project(pid)


def set_status(pid: str, status: str) -> None:
    with conn() as c:
        c.execute("UPDATE projects SET status=?, updated=? WHERE id=?", (status, time.time(), pid))


def get_project(pid: str) -> Optional[dict]:
    with conn() as c:
        r = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not r:
        return None
    d = json.loads(r["data"])
    d.update(id=r["id"], status=r["status"], created=r["created"], updated=r["updated"])
    return d


def list_projects() -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT id FROM projects ORDER BY updated DESC").fetchall()
    return [get_project(r["id"]) for r in rows]


def delete_project(pid: str) -> None:
    with conn() as c:
        for t in ("documents", "runs", "emails", "approvals"):
            c.execute(f"DELETE FROM {t} WHERE project_id=?", (pid,))
        c.execute("DELETE FROM projects WHERE id=?", (pid,))
    audit(pid, "project_deleted")


# ------------------------------------------------------------- documents
def add_document(pid: str, name: str, role: str, supplier: Optional[str], currency: Optional[str], stored_path: str,
                 size: int, extracted: dict, warnings: list[str]) -> dict:
    did = new_id()
    with conn() as c:
        c.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (did, pid, name, role, supplier, currency, stored_path, size, json.dumps(extracted), json.dumps(warnings), time.time()))
    audit(pid, "document_uploaded", {"name": name, "role": role, "supplier": supplier, "size": size}, "user")
    return get_document(did)


def get_document(did: str, with_extracted: bool = True) -> Optional[dict]:
    with conn() as c:
        r = c.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["warnings"] = json.loads(d["warnings"] or "[]")
    d["extracted"] = json.loads(d["extracted"]) if with_extracted and d["extracted"] else None
    return d


def list_documents(pid: str, with_extracted: bool = False) -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT id FROM documents WHERE project_id=? ORDER BY created", (pid,)).fetchall()
    return [get_document(r["id"], with_extracted) for r in rows]


def update_document(did: str, role: Optional[str] = None, supplier: Optional[str] = None, currency: Optional[str] = None) -> None:
    with conn() as c:
        if role is not None:
            c.execute("UPDATE documents SET role=? WHERE id=?", (role, did))
        if supplier is not None:
            c.execute("UPDATE documents SET supplier=? WHERE id=?", (supplier or None, did))
        if currency is not None:
            c.execute("UPDATE documents SET currency=? WHERE id=?", (currency or None, did))


def delete_document(did: str) -> Optional[dict]:
    d = get_document(did, False)
    if d:
        with conn() as c:
            c.execute("DELETE FROM documents WHERE id=?", (did,))
        audit(d["project_id"], "document_removed", {"name": d["name"]}, "user")
    return d


# ------------------------------------------------------------------ runs
def save_run(pid: str, result: dict) -> str:
    rid = new_id()
    with conn() as c:
        c.execute("INSERT INTO runs VALUES (?,?,?,?,?)", (rid, pid, json.dumps(result, default=str),
                                                          result["decision"]["outcome"], time.time()))
        for e in result.get("email_drafts", []):
            c.execute("INSERT INTO emails VALUES (?,?,?,?,?)", (e["id"] + rid[:4], pid, rid, json.dumps(e), time.time()))
    return rid


def latest_run(pid: str) -> Optional[dict]:
    with conn() as c:
        r = c.execute("SELECT * FROM runs WHERE project_id=? ORDER BY created DESC LIMIT 1", (pid,)).fetchone()
    if not r:
        return None
    return {"id": r["id"], "created": r["created"], "outcome": r["outcome"], "result": json.loads(r["result"])}


def list_runs(pid: Optional[str] = None) -> list[dict]:
    with conn() as c:
        if pid:
            rows = c.execute("SELECT id, project_id, outcome, created FROM runs WHERE project_id=? ORDER BY created DESC", (pid,)).fetchall()
        else:
            rows = c.execute("SELECT id, project_id, outcome, created FROM runs ORDER BY created DESC").fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- emails
def list_emails(pid: str, run_id: Optional[str] = None) -> list[dict]:
    with conn() as c:
        if run_id:
            rows = c.execute("SELECT id, data FROM emails WHERE project_id=? AND run_id=? ORDER BY rowid", (pid, run_id)).fetchall()
        else:
            rows = c.execute("SELECT id, data FROM emails WHERE project_id=? ORDER BY rowid", (pid,)).fetchall()
    out = []
    for r in rows:
        d = json.loads(r["data"])
        d["id"] = r["id"]
        out.append(d)
    return out


def add_email(pid: str, run_id: Optional[str], email: dict) -> dict:
    eid = new_id()
    email = dict(email, id=eid)
    with conn() as c:
        c.execute("INSERT INTO emails VALUES (?,?,?,?,?)", (eid, pid, run_id, json.dumps(email), time.time()))
    return email


def update_email(eid: str, fields: dict) -> Optional[dict]:
    with conn() as c:
        r = c.execute("SELECT data, project_id FROM emails WHERE id=?", (eid,)).fetchone()
        if not r:
            return None
        d = json.loads(r["data"])
        for k in ("to", "subject", "body", "status"):
            if k in fields:
                d[k] = fields[k]
        d["id"] = eid
        c.execute("UPDATE emails SET data=?, updated=? WHERE id=?", (json.dumps(d), time.time(), eid))
    audit(r["project_id"], "email_updated", {"email": eid, "status": d.get("status")}, "user")
    return d


# ------------------------------------------------------------- approvals
def add_approval(pid: str, run_id: str, decision: str, approver: str, comment: str) -> dict:
    aid = new_id()
    with conn() as c:
        c.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?,?)", (aid, pid, run_id, decision, approver, comment, time.time()))
    audit(pid, f"human_{decision}", {"run": run_id, "comment": comment}, approver)
    return {"id": aid, "decision": decision, "approver": approver, "comment": comment}


def list_approvals(pid: str) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM approvals WHERE project_id=? ORDER BY created DESC", (pid,)).fetchall()]


def list_audit(pid: Optional[str] = None, limit: int = 200) -> list[dict]:
    with conn() as c:
        if pid:
            rows = c.execute("SELECT * FROM audit WHERE project_id=? ORDER BY id DESC LIMIT ?", (pid, limit)).fetchall()
        else:
            rows = c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
