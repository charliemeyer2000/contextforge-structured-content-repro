# ContextForge: federated tool results with `structuredContent` but empty `content` are dropped

Minimal, self-contained reproduction of a bug in [IBM `mcp-context-forge`](https://github.com/IBM/mcp-context-forge)
(the ContextForge MCP gateway), verified against **v1.0.4** (latest) and present on `main`.

## TL;DR

When a **federated** upstream MCP server returns a *successful* `tools/call` result whose data is only in
`structuredContent` with an **empty `content` array** — which is spec-valid, since unstructured `content` is a
SHOULD, not a MUST, when structured content is present — ContextForge **discards the structured payload** and
returns:

```
{"content":[{"type":"text","text":"Output validation error: outputSchema defined but no structured output returned"}],"isError":true}
```

for **every** tool that declares an `outputSchema`. The real data never reaches the client. (Real-world trigger:
[Brex's MCP server](https://developer.brex.com/) returns exactly this shape — `content: []` + `structuredContent`
— which breaks all of its `outputSchema` tools when federated through ContextForge.)

## Root cause

In `mcpgateway/transports/streamablehttp_transport.py`, `call_tool()`:

```python
result = await tool_service.invoke_tool(...)   # correctly captures result.structured_content
if not result or not result.content:           # <-- fires for structured-only results
    logger.warning("No content returned by tool: %s", name)
    return []                                   # <-- discards result.structured_content
# ... ~130 lines below, the code that WOULD have forwarded it:
#     if structured:
#         return (unstructured, structured)
```

`invoke_tool` captures the upstream `structuredContent` correctly (`tool_service.py`, MCP branch:
`ToolResult(content=..., structured_content=structured, ...)`). But the `if not result.content:` guard returns
`[]` **before** the structured-content handler runs, so the payload is thrown away. The bundled MCP SDK's
server-side validator (`mcp==1.27.2`, `mcp/server/lowlevel/server.py`: `if tool.outputSchema is not None and
maybe_structured_content is None`) then replaces the empty result with the `Output validation error` string.

## The fix (one line)

Only bail when there is **neither** unstructured content **nor** structured content:

```diff
- if not result or not result.content:
+ if not result or (not result.content and not getattr(result, "structured_content", None)):
```

Structured-only results then fall through to the existing handler, which returns `(unstructured, structured)`;
the SDK validates the structured payload against the `outputSchema` (it passes) and the client gets the data.

## Reproduce it (no Docker, no cloud, no secrets)

Requires [`uv`](https://docs.astral.sh/uv/) and Python 3.11–3.13.

```bash
./run.sh
```

The script installs stock `mcp-contextforge-gateway==1.0.4` into a local venv, starts it (SQLite) alongside a
~90-line stdlib-only demo MCP server (`demo_server.py`), federates the demo, and calls its tool through the
gateway **before and after** applying the one-line patch. It's idempotent — re-run it any time.

### Expected output

```
================== BEFORE fix (stock v1.0.4) ==================
  tool          : demo-get-widget
  isError       : True
  content       : ['Output validation error: outputSchema defined but no structured output returned']
  structured    : None
   ^ BUG: the real data (structuredContent) is discarded and replaced with a validation error.

================== AFTER fix ==================
  tool          : demo-get-widget
  isError       : False
  content       : []
  structured    : {'id': 'widget-42', 'name': 'Reproduction Widget', 'price': 9.99}
   ^ FIXED: structuredContent (the real payload) is returned; isError is False.
```

## What's in here

| File | Purpose |
|---|---|
| `demo_server.py` | ~90-line stdlib-only MCP server; returns `{content: [], structuredContent: {...}}` for a tool that declares an `outputSchema`. |
| `run.sh` | One command: install + boot + federate + call (before/after the fix). |
| `mcp_call.py` | Calls `demo-get-widget` through the gateway's `/mcp` endpoint and prints the raw result. |
| `patch.py` | Applies/reverts the one-line fix to the installed `mcpgateway`. |

The env vars in `run.sh` (SQLite, `SSRF_ALLOW_LOCALHOST=true`, admin bootstrap, telemetry off) are **dev-only**
conveniences to make the gateway runnable in one command — none of them affect the bug, which is purely the
`if not result.content` guard.
