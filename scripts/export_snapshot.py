"""Export the verified library into a single shareable HTML page.

Run:  python scripts/export_snapshot.py
Writes docs/artifact/index.html. Only VERIFIED records are included, plus
status counts and the collector test numbers. Nothing in the review queue
(names, links, notes) is exported.
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from civic_library import db  # noqa: E402

PUBLIC_FIELDS = ("name", "description", "organization", "jurisdiction", "category", "source_url",
                 "license", "risks", "human_oversight", "evidence", "last_reviewed", "is_example")

# From docs/collector_findings.md and docs/inventory_findings.md (preliminary labels).
FINDINGS = {
    "date": "2026-12-28",
    "sources": [
        {"name": "Keyword search of the npm registry", "real": 2, "checked": 122},
        {"name": "2025 U.S. Federal AI Use Case Inventory", "real": 90, "checked": 97},
        {"name": "NYC Algorithmic Tools Report", "real": 14, "checked": 16},
    ],
    "reported": [
        {"label": "Description of what it does", "pct": 100},
        {"label": "Any testing or assessment evidence", "pct": 26},
        {"label": "Any human-oversight detail", "pct": 17},
        {"label": "Potential impacts described", "pct": 12},
    ],
    "lesson": ("Searching code sites mostly finds unrelated software. Governments' own AI inventories "
               "point to real agents, but most entries say little about oversight or testing, so a "
               "reviewer must research those before anything is listed here."),
}


def main():
    conn = db.connect()
    data = {
        "agents": [{k: a[k] for k in PUBLIC_FIELDS} for a in db.list_verified_agents(conn)],
        "statuses": db.status_counts(conn),
        "findings": FINDINGS,
        "exported": date.today().isoformat(),
    }
    conn.close()
    template = (ROOT / "docs/artifact/template.html").read_text()
    # "</" is escaped so text from the database can never close the <script> tag.
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out = ROOT / "docs/artifact/index.html"
    out.write_text(template.replace("/*DATA*/null", blob))
    print(f"Wrote {out} with {len(data['agents'])} verified agents. Status counts: {data['statuses']}")


if __name__ == "__main__":
    main()
