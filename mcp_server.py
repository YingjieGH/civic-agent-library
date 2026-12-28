"""Civic Agent Library MCP server.

MCP (Model Context Protocol) lets an AI assistant such as Claude call "tools"
in your program. This server exposes four tools over the same SQLite database
the web app uses:

  search_agents         keyword search (verified records only)
  get_agent             one record by id, with its review status
  submit_agent          suggest a new agent -> goes into the review queue
  list_verified_agents  every published (verified) record

There is deliberately NO tool to verify or publish a record. Only a person
using the web app's review page can do that.

Run (stdio transport, which is what Claude Code / Claude Desktop use):
    python mcp_server.py
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from civic_library import db
from civic_library.seed import seed

server = MCPServer(
    name="civic-agent-library",
    instructions=(
        "A reviewed catalog of AI agents used in the public sector. "
        "search_agents and list_verified_agents only return records a human reviewer verified. "
        "submit_agent adds a suggestion to the review queue; it is never published automatically. "
        "Records with is_example=true are fictional demo data: say so when you mention them."
    ),
)

# Fields returned in search results (full records come from get_agent).
SUMMARY_FIELDS = (
    "id", "name", "organization", "jurisdiction", "category", "description",
    "source_url", "license", "deployment_stage", "last_reviewed", "status", "is_example",
)


def _summary(record: dict) -> dict:
    return {k: record[k] for k in SUMMARY_FIELDS}


def _public_view(record: dict) -> dict:
    """Full record, minus internal reviewer fields."""
    hidden = {"reviewer_notes", "submitted_by"}
    return {k: v for k, v in record.items() if k not in hidden}


@server.tool()
def search_agents(query: str = "", category: str = "", limit: int = 20) -> dict[str, Any]:
    """Search verified public-sector AI agents by keyword.

    Args:
        query: Words to look for in the name, description, organization,
            jurisdiction, category, risks or evidence. Every word must match.
            Leave empty to match everything.
        category: Optional exact category, e.g. "Permitting".
        limit: Maximum number of results (1-50).
    """
    conn = db.connect()
    try:
        results = db.search_agents(conn, query, category=category, limit=max(1, min(limit, 50)))
    finally:
        conn.close()
    return {
        "query": query,
        "count": len(results),
        "note": "Only human-verified records are searched. is_example=true means fictional demo data.",
        "results": [_summary(r) for r in results],
    }


@server.tool()
def get_agent(agent_id: int) -> dict[str, Any]:
    """Get the full record for one agent, including risks, human oversight and evidence.

    Records that are not yet verified are returned with published=false and a
    warning, so you can check on a submission, but they must not be presented
    as reviewed or trustworthy.

    Args:
        agent_id: The record's numeric id (from search_agents or submit_agent).
    """
    conn = db.connect()
    try:
        record = db.get_agent(conn, agent_id)
    finally:
        conn.close()
    if record is None:
        return {"found": False, "error": f"No agent with id {agent_id}."}
    result: dict[str, Any] = {"found": True, "agent": _public_view(record)}
    if not record["published"]:
        result["warning"] = (
            f"This record is '{record['status']}', not verified. It has not passed human "
            "review and must not be presented as a reviewed listing."
        )
    return result


@server.tool()
def submit_agent(
    name: str,
    source_url: str,
    description: str = "",
    organization: str = "",
    jurisdiction: str = "",
    category: str = "",
    license: str = "",
    risks: str = "",
    human_oversight: str = "",
    evidence: str = "",
    deployment_stage: str = "",
    submitted_by: str = "",
) -> dict[str, Any]:
    """Suggest a public-sector AI agent for the library.

    The record is saved with status "submitted" and goes into the human review
    queue. It is NOT published: it will not appear in search_agents or
    list_verified_agents until a reviewer verifies it.

    Args:
        name: Name of the agent or tool.
        source_url: Public URL where a reviewer can check it (http or https).
        description: What the agent does.
        organization: Agency or organization that runs it.
        jurisdiction: Place it serves, e.g. "City of San Jose, CA".
        category: Area of work, e.g. "Permitting", "311", "Benefits".
        license: Software license if known, e.g. "MIT".
        risks: Known risks for residents or staff.
        human_oversight: How people check or override the agent.
        evidence: Links or notes on evaluations, audits or reports.
        deployment_stage: e.g. "Pilot", "Deployed", "Retired".
        submitted_by: Optional name of the person submitting.
    """
    data = {
        "name": name, "source_url": source_url, "description": description,
        "organization": organization, "jurisdiction": jurisdiction, "category": category,
        "license": license, "risks": risks, "human_oversight": human_oversight,
        "evidence": evidence, "deployment_stage": deployment_stage,
    }
    conn = db.connect()
    try:
        record = db.create_agent(
            conn, data, origin="mcp", status="submitted",
            submitted_by=submitted_by or "MCP client",
        )
    except db.ValidationError as exc:
        return {"accepted": False, "error": str(exc)}
    finally:
        conn.close()
    return {
        "accepted": True,
        "id": record["id"],
        "status": record["status"],
        "published": False,
        "message": "Saved to the review queue. A human reviewer must verify it before it is published.",
    }


@server.tool()
def list_verified_agents(limit: int = 100) -> dict[str, Any]:
    """List every agent that a human reviewer has verified (the published library).

    Args:
        limit: Maximum number of results (1-200).
    """
    conn = db.connect()
    try:
        results = db.list_verified_agents(conn, limit=max(1, min(limit, 200)))
    finally:
        conn.close()
    return {
        "count": len(results),
        "note": "is_example=true means fictional demo data.",
        "agents": [_summary(r) for r in results],
    }


def main() -> None:
    conn = db.connect()
    seed(conn)  # make sure the example records exist on first run
    conn.close()
    server.run("stdio")


if __name__ == "__main__":
    main()
