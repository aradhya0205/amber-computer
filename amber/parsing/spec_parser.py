"""Technical requirement extraction (from spec documents or manual entry)."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ..documents.extract import ExtractedDocument
from .evidence import make_evidence
from .normalize import find_measures, norm_text, parse_quantity, to_base

TERMS_PATH = Path(__file__).with_name("terminology.json")

CERT_RE = re.compile(
    r"\b(c?UL(?:us)?|IEC|EN|IEEE|NFPA|ISO|ANSI|CSA|ASHRAE|AHRI|ETL)\s*(?:std\.?|standard)?\s*[-–]?\s*(\d{2,5}(?:[-.]\d+)*[A-Z]?)\b",
    re.I)

GE_RE = re.compile(r"(minimum|\bmin\b\.?|at least|not less than|no less than|or greater|or more|or higher|>=|≥|greater than or equal)", re.I)
LE_RE = re.compile(r"(maximum|\bmax\b\.?|not exceed|not to exceed|shall not exceed|no more than|not more than|or less|or lower|<=|≤|less than or equal|up to)", re.I)
CRIT_RE = re.compile(r"\b(critical|mandatory|essential|must|required|\[c\]|\(c\)|shall)\b", re.I)
NONCRIT_RE = re.compile(r"\b(desirable|preferred|optional|nice to have|should|may|advisory|non-critical|informational)\b", re.I)
REQ_LINE_RE = re.compile(r"\b(shall|must|required|minimum|maximum|at least|not exceed|listed|certified|compliant with|conform)\b", re.I)


@lru_cache(maxsize=1)
def load_terms() -> dict:
    return json.loads(TERMS_PATH.read_text(encoding="utf-8"))


def identify_parameter(text: str) -> tuple[Optional[str], Optional[str]]:
    """Return (parameter_id, matched_alias) for the most specific alias in text."""
    t = norm_text(text)
    best = (None, None, 0)
    for pid, spec in load_terms()["parameters"].items():
        for alias in spec["aliases"]:
            if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", t):
                if len(alias) > best[2]:
                    best = (pid, alias, len(alias))
                break
    return best[0], best[1]


def normalize_cert(code: str, number: str) -> str:
    code = code.upper().replace("CULUS", "UL").replace("ULUS", "UL").replace("CUL", "UL")
    return f"{code} {number.upper()}"


def parse_requirement_text(text: str, req_id: str, critical: Optional[bool] = None,
                           evidence: Optional[dict] = None, explicit_value: Optional[str] = None,
                           explicit_unit: Optional[str] = None, explicit_operator: Optional[str] = None,
                           parameter_hint: Optional[str] = None) -> dict:
    """Turn a requirement sentence (or table row) into a structured, checkable requirement."""
    warnings: list[str] = []
    full = " ".join(x for x in [parameter_hint, text, explicit_value or "", explicit_unit or ""] if x)
    if critical is None:
        explicit = re.search(r"[(\[]\s*(critical|mandatory|essential|desirable|optional|preferred|nice to have|advisory)\s*[)\]]",
                             text, re.I)
        if explicit:  # an explicit priority marker always wins over wording such as "shall"
            critical = explicit.group(1).lower() in ("critical", "mandatory", "essential")
        elif NONCRIT_RE.search(text) and not re.search(r"\b(critical|mandatory|must|shall)\b", text, re.I):
            critical = False
        elif CRIT_RE.search(text):
            critical = True
        else:
            critical = True
            warnings.append("Criticality not stated – treated as CRITICAL (conservative default); review and adjust")
    req: dict = {
        "id": req_id, "text": text.strip(), "critical": bool(critical), "evidence": evidence,
        "type": None, "parameter": None, "label": None, "operator": None, "value": None, "value_max": None,
        "unit": None, "dimension": None, "base_value": None, "base_value_max": None, "keywords": [], "warnings": warnings,
    }
    # 1) certification / standard
    cert = CERT_RE.search(full)
    pid, alias = identify_parameter(parameter_hint or text)
    if cert and (pid is None or re.search(r"listed|certif|complian|conform|approv|standard|tested", full, re.I)):
        req.update(type="certification", parameter="certification", label=normalize_cert(*cert.groups()),
                   operator="certified", value=normalize_cert(*cert.groups()))
        return req
    # 2) quantity
    if re.search(r"\b(quantity|qty|number of units|no\. of units)\b", full, re.I) and not pid:
        q = parse_quantity(explicit_value or text)
        req.update(type="quantity", parameter="quantity", label="Quantity", operator=explicit_operator or "=", value=q.value, unit=q.unit)
        return req
    measures = []
    if explicit_value:
        mv = find_measures(f"{explicit_value} {explicit_unit or ''}")
        measures = mv
    if not measures:
        measures = find_measures(text)
    if pid:
        spec = load_terms()["parameters"][pid]
        req["parameter"], req["label"] = pid, spec["label"]
        req["keywords"] = spec["aliases"]
        dims = spec["dimension"]
        if dims:
            measures = [m for m in measures if m.dimension in dims] or measures
    if measures:
        op = explicit_operator
        if not op:
            rng = re.search(r"(\d[\d,.]*)\s*(?:-|–|to)\s*(\d[\d,.]*)\s*([A-Za-z%°/()]+)", full)
            if re.search(r"\bbetween\b", full, re.I) and len(measures) >= 2:
                op = "range"
            elif rng and len(measures) == 1 and re.search(r"range", full, re.I):
                op = "range"
                lo = to_base(float(rng.group(1).replace(",", "")), rng.group(3))
                if lo:
                    measures = [lo, measures[0]]
            elif GE_RE.search(full):
                op = ">="
            elif LE_RE.search(full):
                op = "<="
            else:
                op = "="
                if pid in ("rated_capacity", "cooling_capacity", "efficiency", "battery_runtime", "warranty",
                           "short_circuit_rating", "airflow", "rated_current"):
                    op = ">="
                    warnings.append("No explicit operator – interpreted as a minimum (≥) for this parameter type")
                elif pid in ("noise", "lead_time", "weight"):
                    op = "<="
                    warnings.append("No explicit operator – interpreted as a maximum (≤) for this parameter type")
        m0 = measures[0]
        req.update(type="numeric", operator=op, value=m0.value, unit=m0.unit, dimension=m0.dimension, base_value=m0.base_value)
        if op == "range" and len(measures) >= 2:
            lo, hi = sorted([measures[0], measures[1]], key=lambda m: m.base_value)
            req.update(value=lo.value, value_max=hi.value, base_value=lo.base_value, base_value_max=hi.base_value, unit=hi.unit)
        if not req["parameter"]:
            req["parameter"] = "generic"
            req["label"] = _keyword_label(text)
            req["keywords"] = [req["label"].lower()] if req["label"] else []
            warnings.append("Parameter not in terminology dictionary – matched by keyword only")
        return req
    # 3) textual requirement (battery type, refrigerant, model, enclosure...)
    value_text = explicit_value
    if not value_text:
        vm = None
        for pat in (r"(?:shall be|must be|shall use|must use|to be|is to be)\s+([A-Za-z0-9][\w\s\-/+.]{1,40})",
                    r":\s*([A-Za-z0-9][\w\s\-/+.]{1,40})", r"type\s+([A-Za-z0-9][\w\s\-/+.]{1,40})"):
            vm = re.search(pat, text, re.I)
            if vm:
                break
        value_text = re.sub(r"\s*\((?:critical|mandatory|desirable|optional)\)\s*$", "", vm.group(1).strip(" ."), flags=re.I) if vm else None
    req.update(type="text", operator="contains", value=value_text, parameter=pid or "generic",
               label=(load_terms()["parameters"][pid]["label"] if pid else _keyword_label(text)))
    if pid:
        req["keywords"] = load_terms()["parameters"][pid]["aliases"]
    if not value_text:
        warnings.append("Could not identify a checkable value – manual review required")
        req["type"] = "manual"
    return req


def _keyword_label(text: str) -> str:
    t = re.sub(r"^\s*(?:[\d.]+|req[-\s]?\d+|[A-Z]{1,4}-\d+)\s*[:.)-]?\s*", "", text, flags=re.I)
    t = re.sub(r"\b(the|unit|units|system|equipment|shall|must|have|be|a|an|of|with|provide|provided)\b", " ", t, flags=re.I)
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]+", t)][:4]
    return " ".join(words).strip().capitalize()


SPEC_HEADER = {
    "id": ["id", "req", "req.", "req id", "req. id", "req no", "req. no", "ref", "ref.", "ref no", "clause", "item", "item no",
           "no", "no.", "#", "requirement id", "requirement no", "spec id", "spec ref", "sl no", "s/n"],
    "param": ["parameter", "requirement", "description", "specification", "attribute", "characteristic", "feature"],
    "value": ["value", "criteria", "required value", "target", "spec", "specified value", "acceptance criteria", "requirement value"],
    "unit": ["unit", "units", "uom"],
    "operator": ["operator", "condition", "comparison"],
    "priority": ["priority", "criticality", "critical", "mandatory", "importance", "type", "category"],
}


def _spec_header(row: list[str]) -> dict[str, int]:
    m: dict[str, int] = {}
    second_param = None
    for i, c in enumerate(row):
        c = re.sub(r"\s*\(.*?\)\s*$", "", norm_text(c)).strip(" :")  # "Mandatory (Y/N)" -> "mandatory"
        for k, syns in SPEC_HEADER.items():
            if c in syns:
                if k not in m:
                    m[k] = i
                elif k == "param" and second_param is None:
                    second_param = i  # both "Parameter" and "Requirement" columns present
                break
    if "value" not in m and second_param is not None:
        m["value"] = second_param
    return m


OP_WORDS = {"min": ">=", "minimum": ">=", ">=": ">=", "≥": ">=", "max": "<=", "maximum": "<=", "<=": "<=", "≤": "<=",
            "=": "=", "equal": "=", "exact": "=", "range": "range", "between": "range", "contains": "contains"}


def _alnum(s: str) -> str:
    return "".join(ch for ch in norm_text(s) if ch.isalnum())


def extract_requirements(doc: ExtractedDocument, prefix: str = "REQ") -> list[dict]:
    reqs: list[dict] = []
    used_lines: set[str] = set()
    n = 0
    for p in doc.pages:
        if not p.readable:
            continue
        for t in p.tables:
            hmap, start = {}, None
            for i, row in enumerate(t[:5]):
                hm = _spec_header(row)
                if "param" in hm:
                    hmap, start = hm, i
                    break
            if start is None:
                continue
            for row in t[start + 1:]:
                cells = row + [""] * 8
                param = cells[hmap["param"]]
                if not param.strip():
                    continue
                n += 1
                rid = cells[hmap["id"]].strip() if "id" in hmap and cells[hmap["id"]].strip() else f"{prefix}-{n:03d}"
                value = cells[hmap["value"]] if "value" in hmap else None
                unit = cells[hmap["unit"]] if "unit" in hmap else None
                opw = norm_text(cells[hmap["operator"]]) if "operator" in hmap else ""
                prio = norm_text(cells[hmap["priority"]]) if "priority" in hmap else ""
                critical = None
                if prio:
                    if re.search(r"critical|mandatory|must|^yes$|^y$|^true$|^1$|^x$|high|essential|^c$|^m$", prio):
                        critical = True
                    elif re.search(r"^no?$|^false$|^0$|desirable|optional|preferred|low|nice|non", prio):
                        critical = False
                joined = " | ".join(c for c in row if c)
                ev = make_evidence(doc, p.page, joined, "table", 0.9)
                text = f"{param} {value or ''} {unit or ''}".strip()
                req = parse_requirement_text(text, rid, critical, ev, value or None, unit or None,
                                             OP_WORDS.get(opw) if opw else None, parameter_hint=param)
                reqs.append(req)
                used_lines.add(_alnum(joined))
        for ln in (p.text or "").splitlines():
            s = ln.strip()
            if len(s) < 12 or _alnum(s) in used_lines:
                continue
            if any(_alnum(s) in u or u in _alnum(s) for u in used_lines if len(u) > 15):
                continue
            if not REQ_LINE_RE.search(s):
                continue
            # only accept free-text clauses that contain something checkable
            if not (CERT_RE.search(s) or find_measures(s) or identify_parameter(s)[0]):
                continue
            idm = re.match(r"^\s*((?:REQ|SPEC|TS|TR)[-\s]?\d+[\w.-]*|\d+(?:\.\d+){1,4})\s*[:.)-]?\s*", s, re.I)
            n += 1
            rid = idm.group(1) if idm else f"{prefix}-{n:03d}"
            ev = make_evidence(doc, p.page, s, "text", 0.85)
            reqs.append(parse_requirement_text(s, rid, None, ev))
    # de-duplicate ids
    seen: dict[str, int] = {}
    for r in reqs:
        if r["id"] in seen:
            seen[r["id"]] += 1
            r["id"] = f"{r['id']}-{seen[r['id']]}"
        else:
            seen[r["id"]] = 0
    return reqs


def requirement_from_manual(entry: dict, idx: int) -> dict:
    """Manual requirement entered in the UI: {text, value?, unit?, operator?, critical?}."""
    rid = entry.get("id") or f"MAN-{idx:03d}"
    req = parse_requirement_text(entry.get("text", ""), rid, entry.get("critical"), None,
                                 entry.get("value") or None, entry.get("unit") or None,
                                 OP_WORDS.get(str(entry.get("operator", "")).lower()) if entry.get("operator") else None,
                                 parameter_hint=entry.get("parameter"))
    req["source"] = "manual"
    return req
