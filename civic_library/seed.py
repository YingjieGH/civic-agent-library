"""Seed the database with five clearly labeled EXAMPLE records.

These are fictional. They exist so the web app and MCP tools have something to
show. Every one is marked is_example=1, starts with "[EXAMPLE]" in its name,
and points to example.org (a domain reserved for documentation).

Run:  python -m civic_library.seed           (adds the examples if missing)
      python -m civic_library.seed --reset   (deletes the database first)
"""

from __future__ import annotations

import sys
from datetime import date

from . import db

SEED_REVIEWER = "Seed data (fictional example)"

EXAMPLES = [
    {
        "status": "verified",
        "name": "[EXAMPLE] Permit Helper Assistant",
        "description": "Fictional chatbot that answers resident questions about residential "
                       "building permits and links to the official application forms.",
        "organization": "Example City Department of Building Services",
        "jurisdiction": "Example City, USA (fictional)",
        "category": "Permitting",
        "source_url": "https://example.org/civic-agents/permit-helper",
        "license": "MIT",
        "risks": "May give outdated fee or zoning information; could be mistaken for legal advice.",
        "human_oversight": "Answers cite the official permit page. Staff review chat logs weekly; "
                           "residents can request a human planner at any time.",
        "evidence": "Fictional pilot report: 1,200 conversations reviewed, 94% judged accurate by staff.",
    },
    {
        "status": "verified",
        "name": "[EXAMPLE] 311 Request Triage Agent",
        "description": "Fictional agent that reads incoming 311 service requests, suggests a "
                       "category and department, and drafts a response for staff to approve.",
        "organization": "Example County 311 Office",
        "jurisdiction": "Example County, USA (fictional)",
        "category": "Service Requests",
        "source_url": "https://example.org/civic-agents/311-triage",
        "license": "Apache-2.0",
        "risks": "Misrouting urgent safety issues; uneven accuracy across languages and neighborhoods.",
        "human_oversight": "Agent only suggests. A staff member approves every routing decision; "
                           "safety keywords always escalate to a supervisor.",
        "evidence": "Fictional evaluation: routing suggestions matched staff decisions 88% of the time.",
    },
    {
        "status": "verified",
        "name": "[EXAMPLE] Public Records Request Summarizer",
        "description": "Fictional tool that summarizes long public-records requests and lists "
                       "which departments likely hold responsive documents.",
        "organization": "Example State Records Office",
        "jurisdiction": "Example State, USA (fictional)",
        "category": "Public Records",
        "source_url": "https://example.org/civic-agents/records-summarizer",
        "license": "CC-BY-4.0 (documentation), MIT (code)",
        "risks": "Summaries may drop details that change the legal scope of a request.",
        "human_oversight": "Records officers read the full original request before responding; "
                           "the summary is a reading aid only.",
        "evidence": "Fictional time study: average intake time fell from 14 to 9 minutes.",
    },
    {
        "status": "needs_review",
        "name": "[EXAMPLE] Benefits Eligibility Pre-Screener",
        "description": "Fictional agent that asks residents a few questions and lists benefit "
                       "programs they might qualify for.",
        "organization": "Example County Social Services",
        "jurisdiction": "Example County, USA (fictional)",
        "category": "Social Services",
        "source_url": "https://example.org/civic-agents/benefits-prescreener",
        "license": "Unknown",
        "risks": "High impact: a wrong 'not eligible' answer could stop someone from applying.",
        "human_oversight": "",
        "evidence": "",
    },
    {
        "status": "discovered",
        "name": "[EXAMPLE] Meeting Minutes Drafting Agent",
        "description": "Fictional agent that drafts city council meeting minutes from recordings.",
        "organization": "Example Town Clerk",
        "jurisdiction": "Example Town, USA (fictional)",
        "category": "Transparency",
        "source_url": "https://example.org/civic-agents/minutes-drafter",
        "license": "",
        "risks": "",
        "human_oversight": "",
        "evidence": "",
    },
]


def seed(conn) -> int:
    """Insert any example records that are missing. Returns how many were added."""
    added = 0
    for example in EXAMPLES:
        data = dict(example)
        status = data.pop("status")
        exists = conn.execute(
            "SELECT 1 FROM agents WHERE source_url = ?", (data["source_url"],)
        ).fetchone()
        if exists:
            continue
        record = db.create_agent(
            conn, data, origin="seed", status=status, is_example=True, submitted_by=SEED_REVIEWER
        )
        if status in ("verified", "needs_review"):
            conn.execute(
                "UPDATE agents SET last_reviewed = ?, reviewed_by = ? WHERE id = ?",
                (date.today().isoformat(), SEED_REVIEWER, record["id"]),
            )
            conn.commit()
        added += 1
    return added


def main(argv: list[str]) -> None:
    path = db.db_path()
    if "--reset" in argv and path.exists():
        path.unlink()
        print(f"Deleted {path}")
    conn = db.connect(path)
    added = seed(conn)
    print(f"Database: {path}")
    print(f"Added {added} example record(s). Status counts: {db.status_counts(conn)}")


if __name__ == "__main__":
    main(sys.argv[1:])
