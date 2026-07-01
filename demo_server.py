#!/usr/bin/env python3
"""Minimal MCP server (Streamable HTTP) that reproduces the ContextForge bug.

It advertises ONE tool that declares an `outputSchema`, and on tools/call returns a SUCCESS
result whose data is ONLY in `structuredContent` — with an EMPTY `content` array. This is
spec-valid (the MCP spec makes unstructured `content` a SHOULD, not a MUST, when structured
content is returned) and is exactly what real servers such as Brex's MCP do.

No dependencies — Python stdlib only.
"""
import json
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOOL = {
    "name": "get_widget",
    "description": "Returns a widget as structured-only output (empty content + structuredContent).",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "outputSchema": {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "name": {"type": "string"},
            "price": {"type": "number"},
        },
        "required": ["id", "name", "price"],
        "additionalProperties": False,
    },
}

# The real payload — returned ONLY via structuredContent, with content == [] (like Brex).
DATA = {"id": "widget-42", "name": "Reproduction Widget", "price": 9.99}


def _result(id_, result):
    return {"jsonrpc": "2.0", "id": id_, "result": result}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def _json(self, obj, session=None, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if session:
            self.send_header("Mcp-Session-Id", session)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(n) or b"{}")
        method, id_ = req.get("method"), req.get("id")
        if method == "initialize":
            self._json(
                _result(id_, {
                    "protocolVersion": req.get("params", {}).get("protocolVersion", "2025-06-18"),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "structured-only-demo", "version": "1.0.0"},
                }),
                session=uuid.uuid4().hex,
            )
        elif id_ is None:  # notifications (e.g. notifications/initialized) — no response body
            self.send_response(202)
            self.end_headers()
        elif method == "tools/list":
            self._json(_result(id_, {"tools": [TOOL]}))
        elif method == "tools/call":
            # THE REPRODUCTION: success, data only in structuredContent, content == [].
            self._json(_result(id_, {"content": [], "structuredContent": DATA, "isError": False}))
        else:
            self._json({"jsonrpc": "2.0", "id": id_,
                        "error": {"code": -32601, "message": f"method not found: {method}"}})

    def do_GET(self):   # optional SSE stream — not needed; tell the client there's none
        self.send_response(405)
        self.end_headers()

    def do_DELETE(self):  # session termination
        self.send_response(200)
        self.end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    print(f"[demo-mcp] structured-only MCP server on http://0.0.0.0:{port}/", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
