"""Call every MCP tool once, the same way Claude would, and print the results.

Run:  python scripts/try_mcp_tools.py

This starts mcp_server.py as a child process, connects to it over stdio,
lists its tools, then calls each one. Use it to check the server works
before connecting it to Claude.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parent.parent


def show(title, result):
    print(f"\n=== {title} ===")
    data = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
    if data is None:
        data = [getattr(c, "text", c) for c in result.content]
    print(json.dumps(data, indent=2, default=str)[:1800])


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "mcp_server.py")],
        cwd=str(ROOT),
        env={**os.environ},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("Tools offered by the server:")
            for t in tools.tools:
                print(f"  - {t.name}: {t.description.splitlines()[0]}")

            show("search_agents(query='permit')",
                 await session.call_tool("search_agents", {"query": "permit"}))
            show("list_verified_agents()",
                 await session.call_tool("list_verified_agents", {}))
            show("get_agent(agent_id=1)",
                 await session.call_tool("get_agent", {"agent_id": 1}))
            submitted = await session.call_tool("submit_agent", {
                "name": "Test Agent from MCP",
                "source_url": "https://example.org/civic-agents/mcp-test",
                "description": "Submitted by scripts/try_mcp_tools.py",
            })
            show("submit_agent(...)", submitted)
            show("search_agents(query='Test Agent') -> should be empty (not verified yet)",
                 await session.call_tool("search_agents", {"query": "Test Agent"}))


if __name__ == "__main__":
    asyncio.run(main())
