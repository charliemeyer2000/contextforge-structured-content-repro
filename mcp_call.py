#!/usr/bin/env python3
"""Call `demo-get-widget` through the ContextForge gateway and print the raw result."""
import anyio, os
from mcp.client.streamable_http import streamablehttp_client
from mcp import ClientSession

URL = os.environ.get("GATEWAY_MCP_URL", "http://127.0.0.1:4444/mcp")
TOKEN = os.environ.get("GATEWAY_TOKEN", "")

async def main():
    headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    async with streamablehttp_client(URL, headers=headers) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            tgt = next((t.name for t in tools.tools if "widget" in t.name), None)
            assert tgt, f"demo tool not visible via {URL}; tools={[t.name for t in tools.tools]}"
            res = await s.call_tool(tgt, {})
            print(f"  tool          : {tgt}")
            print(f"  isError       : {res.isError}")
            print(f"  content       : {[getattr(c, 'text', c) for c in (res.content or [])]}")
            print(f"  structured    : {res.structuredContent}")

anyio.run(main)
