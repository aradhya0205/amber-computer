"""MCP-compatible tool registry.

Each specialist capability is exposed as a tool with a name, description
and JSON-Schema `inputSchema` – the exact shape used by the Model Context
Protocol `tools/list` and `tools/call` methods. The Conductor calls the
specialist agents *only* through this registry, and the same registry is
served over stdio by `amber.mcp_tools.server` so any MCP client can call
the agents too.

Every call is recorded (tool, duration, success, error) for the audit trail.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..agents import bid_leveling, spec_compliance
from ..documents.extract import ExtractedDocument, extract_document
from ..parsing.evidence import verify_evidence
from ..parsing.quote_parser import parse_quote
from ..parsing.spec_parser import extract_requirements


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[dict], Any]


@dataclass
class ToolRegistry:
    tools: dict[str, Tool] = field(default_factory=dict)
    call_log: list[dict] = field(default_factory=list)

    def register(self, name: str, description: str, input_schema: dict):
        def deco(fn):
            self.tools[name] = Tool(name, description, input_schema, fn)
            return fn
        return deco

    def list_tools(self) -> list[dict]:
        return [{"name": t.name, "description": t.description, "inputSchema": t.input_schema} for t in self.tools.values()]

    def call_tool(self, name: str, arguments: dict) -> dict:
        """MCP `tools/call` semantics: returns {content, structuredContent, isError}."""
        t0 = time.perf_counter()
        entry = {"tool": name, "started": time.time(), "ok": False, "error": None}
        try:
            if name not in self.tools:
                raise KeyError(f"Unknown tool '{name}'")
            tool = self.tools[name]
            _validate(arguments, tool.input_schema)
            result = tool.handler(arguments)
            entry["ok"] = True
            return {"content": [{"type": "text", "text": json.dumps(result, default=str)[:20000]}],
                    "structuredContent": result, "isError": False}
        except Exception as exc:  # errors are returned, not raised (MCP convention)
            entry["error"] = f"{type(exc).__name__}: {exc}"
            return {"content": [{"type": "text", "text": entry["error"]}], "structuredContent": None, "isError": True}
        finally:
            entry["duration_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            self.call_log.append(entry)


def _validate(args: dict, schema: dict) -> None:
    if not isinstance(args, dict):
        raise TypeError("arguments must be an object")
    for key in schema.get("required", []):
        if key not in args:
            raise ValueError(f"Missing required argument '{key}'")
    for key, spec in schema.get("properties", {}).items():
        if key in args and "type" in spec:
            expected = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float)}[spec["type"]]
            if not isinstance(args[key], expected):
                raise TypeError(f"Argument '{key}' must be of type {spec['type']}")


def _docs(arg: list[dict]) -> list[ExtractedDocument]:
    return [ExtractedDocument.from_dict(d) for d in arg]


def build_registry() -> ToolRegistry:
    reg = ToolRegistry()

    @reg.register("extract_document", "Extract text and tables (with page numbers) from a PDF/DOCX/XLSX/CSV/TXT file.",
                  {"type": "object", "properties": {"path": {"type": "string"}, "name": {"type": "string"}},
                   "required": ["path"]})
    def _extract(a):
        return extract_document(a["path"], a.get("name")).to_dict()

    @reg.register("parse_quotation", "Parse an extracted supplier quotation into structured commercial fields with evidence.",
                  {"type": "object", "properties": {"document": {"type": "object"}, "supplier_override": {"type": "string"},
                                                    "currency_override": {"type": "string"},
                                                    "date_format": {"type": "string"}},
                   "required": ["document"]})
    def _parse(a):
        return parse_quote(ExtractedDocument.from_dict(a["document"]), a.get("supplier_override") or None,
                           a.get("currency_override") or None, a.get("date_format") or "dmy")

    @reg.register("extract_requirements", "Extract checkable technical requirements from a specification document.",
                  {"type": "object", "properties": {"document": {"type": "object"}}, "required": ["document"]})
    def _reqs(a):
        return {"requirements": extract_requirements(ExtractedDocument.from_dict(a["document"]))}

    @reg.register("bid_leveling_evaluate",
                  "Bid Leveling Agent: normalise quotations, detect missing/hidden costs and compute comparable totals.",
                  {"type": "object", "properties": {"quotes": {"type": "array"}, "project": {"type": "object"}},
                   "required": ["quotes", "project"]})
    def _bid(a):
        return bid_leveling.run(a["quotes"], a["project"])

    @reg.register("spec_compliance_evaluate",
                  "Spec Compliance Agent: check every supplier against every requirement with evidence.",
                  {"type": "object", "properties": {"requirements": {"type": "array"},
                                                    "supplier_documents": {"type": "object"},
                                                    "quotes_by_supplier": {"type": "object"}},
                   "required": ["requirements", "supplier_documents"]})
    def _spec(a):
        sd = {k: _docs(v) for k, v in a["supplier_documents"].items()}
        return spec_compliance.run(a["requirements"], sd, a.get("quotes_by_supplier") or {})

    @reg.register("verify_evidence", "Verify that an evidence snippet appears on the cited page of the cited document.",
                  {"type": "object", "properties": {"evidence": {"type": "object"}, "documents": {"type": "array"}},
                   "required": ["evidence", "documents"]})
    def _verify(a):
        docs = {d.name: d for d in _docs(a["documents"])}
        ok, reason = verify_evidence(a["evidence"], docs)
        return {"verified": ok, "reason": reason}

    return reg
