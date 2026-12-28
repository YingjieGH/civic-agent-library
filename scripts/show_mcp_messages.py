"""Show the raw MCP messages between a client (like Claude) and mcp_server.py.

Run:  python scripts/show_mcp_messages.py

No MCP library is used on the client side here: we write JSON lines to the
server's stdin and read JSON lines from its stdout, exactly what Claude does.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
server = subprocess.Popen(
    [sys.executable, str(ROOT / "mcp_server.py")],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    text=True, cwd=ROOT,
)


def short(obj, limit=900):
    text = json.dumps(obj, indent=2, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "\n  ... (cut for length)"


def send(message, label):
    print(f"\n{'─' * 70}\n{label}\n\nCLAUDE ──► SERVER")
    print(short(message))
    server.stdin.write(json.dumps(message) + "\n")
    server.stdin.flush()
    if "id" not in message:          # notifications get no reply
        return None
    while True:
        reply = json.loads(server.stdout.readline())
        if reply.get("id") == message["id"]:
            break
    print("\nSERVER ──► CLAUDE")
    shown = reply
    # Tool results come back twice (as text and as structured data); show one.
    result = reply.get("result", {})
    if "structuredContent" in result:
        shown = {"jsonrpc": "2.0", "id": reply["id"], "result": {"structuredContent": result["structuredContent"]}}
    print(short(shown))
    return reply


send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {},
    "clientInfo": {"name": "demo-client", "version": "1.0"}}},
    "STEP 1  Handshake: client and server introduce themselves")
send({"jsonrpc": "2.0", "method": "notifications/initialized"},
     "STEP 2  Client confirms it is ready (a notification, so no reply)")

tools = send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
             "STEP 3  'What tools do you have?'  (Claude reads these descriptions)")

send({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
      "params": {"name": "search_agents", "arguments": {"query": "permit"}}},
     "STEP 4  Claude decided search_agents fits 'find permitting agents'")

send({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
      "params": {"name": "get_agent", "arguments": {"agent_id": 4}}},
     "STEP 5  Asking for a record that is NOT verified yet")

send({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
      "params": {"name": "verify_agent", "arguments": {"agent_id": 4}}},
     "STEP 6  Trying a tool that does not exist (there is no way to publish)")

server.stdin.close()
server.wait(timeout=10)
print(f"\n{'─' * 70}\nTools the server offered: {[t['name'] for t in tools['result']['tools']]}")
