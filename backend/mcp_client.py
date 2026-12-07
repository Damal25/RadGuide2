"""MCP client/host: spawns the RadGuide MCP server over stdio and calls its tools (JSON-RPC 2.0)."""
import asyncio, json, sys
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from . import config


class MCPHub:
    def __init__(self):
        self.stack, self.session, self.tools, self._lock = AsyncExitStack(), None, [], asyncio.Lock()

    async def start(self):
        params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(config.ROOT))
        r, w = await self.stack.enter_async_context(stdio_client(params))
        self.session = await self.stack.enter_async_context(ClientSession(r, w))
        await self.session.initialize()
        self.tools = (await self.session.list_tools()).tools

    async def stop(self):
        await self.stack.aclose()

    def tool_specs(self):
        return [{"name": t.name, "description": t.description, "parameters": t.inputSchema} for t in self.tools]

    async def call(self, name: str, args: dict):
        async with self._lock:
            res = await self.session.call_tool(name, args)
        sc = getattr(res, "structuredContent", None)
        if sc:
            return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
        text = "".join(getattr(c, "text", "") for c in res.content)
        try:
            return json.loads(text)
        except Exception:
            return {"raw": text}


hub = MCPHub()
