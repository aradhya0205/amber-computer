"""Minimal MCP server over stdio (JSON-RPC 2.0, newline-delimited).

Exposes the AMBER specialist agents as MCP tools to any MCP client:

    python -m amber.mcp_tools.server

Implements `initialize`, `notifications/initialized`, `ping`, `tools/list`
and `tools/call`. Written without the official `mcp` SDK because, on the
development machine, that SDK's `cryptography` dependency is blocked by
Windows Application Control. The wire format follows the MCP specification.
"""
from __future__ import annotations

import json
import sys
from typing import Any, Optional

from .. import __version__
from .registry import build_registry

PROTOCOL_VERSION = "2025-06-18"


class MCPServer:
    def __init__(self):
        self.registry = build_registry()
        self.initialized = False

    def handle(self, msg: dict) -> Optional[dict]:
        method = msg.get("method")
        mid = msg.get("id")
        params = msg.get("params") or {}
        if mid is None:  # notification – no response
            if method == "notifications/initialized":
                self.initialized = True
            return None
        try:
            if method == "initialize":
                result: Any = {
                    "protocolVersion": params.get("protocolVersion", PROTOCOL_VERSION),
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "amber-procurement", "version": __version__},
                    "instructions": "AMBER procurement agents: bid leveling, spec compliance, evidence verification.",
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.registry.list_tools()}
            elif method == "tools/call":
                result = self.registry.call_tool(params.get("name", ""), params.get("arguments") or {})
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        except Exception as exc:  # pragma: no cover
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(exc)}}


def main() -> None:
    server = MCPServer()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                         "error": {"code": -32700, "message": "Parse error"}}) + "\n")
            sys.stdout.flush()
            continue
        resp = server.handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, default=str) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
