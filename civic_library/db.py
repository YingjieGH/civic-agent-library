"""Database layer for Civic Agent Library.

Both the web app (app.py) and the MCP server (mcp_server.py) import this
module, so they always read and write the same SQLite file with the same rules.

Key rule: records created by users, the MCP server, or the collector can never
be created as "verified". Only a human reviewer, through set_status(), can
publish a record.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "civic_agents.db"

# The five review statuses, in the order a record normally moves through them.
STATUSES = ("discovered", "submitted", "needs_review", "verified", "archived")
PUBLIC_STATUS = "verified"

# Statuses a new record is allowed to start in. "verified" is deliberately absent.
INTAKE_STATUSES = {"discovered", "submitted"}

# Where a record came from.
ORIGINS = ("seed", "web_form", "mcp", "collector")

# Fields a submitter may fill in.
EDITABLE_FIELDS = (
    "name",
    "description",
    "organization",
    "jurisdiction",
    "category",
    "source_url",
    "license",
    "risks",
    "human_oversight",
    "evidence",
    "deployment_stage",
)

# Columns added after the first version. connect() adds any that are missing,
# so older database files keep working.
MIGRATIONS = {
    "deployment_stage": "ALTER TABLE agents ADD COLUMN deployment_stage TEXT NOT NULL DEFAULT ''",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL,
    description     TEXT    NOT NULL DEFAULT '',
    organization    TEXT    NOT NULL DEFAULT '',
    jurisdiction    TEXT    NOT NULL DEFAULT '',
    category        TEXT    NOT NULL DEFAULT '',
    source_url      TEXT    NOT NULL,
    license         TEXT    NOT NULL DEFAULT 'Unknown',
    risks           TEXT    NOT NULL DEFAULT '',
    human_oversight TEXT    NOT NULL DEFAULT '',
    evidence        TEXT    NOT NULL DEFAULT '',
    deployment_stage TEXT   NOT NULL DEFAULT '',  -- e.g. Pilot, Deployed, Retired
    status          TEXT    NOT NULL DEFAULT 'submitted'
                    CHECK (status IN ('discovered','submitted','needs_review','verified','archived')),
    origin          TEXT    NOT NULL DEFAULT 'web_form'
                    CHECK (origin IN ('seed','web_form','mcp','collector')),
    is_example      INTEGER NOT NULL DEFAULT 0,
    submitted_by    TEXT    NOT NULL DEFAULT '',
    last_reviewed   TEXT,               -- ISO date, set only by a reviewer
    reviewed_by     TEXT    NOT NULL DEFAULT '',
    reviewer_notes  TEXT    NOT NULL DEFAULT '',
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_agents_source_url ON agents(source_url);
CREATE INDEX IF NOT EXISTS idx_agents_status ON agents(status);

-- Audit trail: every status change is recorded here and never deleted.
CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id    INTEGER NOT NULL REFERENCES agents(id),
    old_status  TEXT,
    new_status  TEXT    NOT NULL,
    changed_by  TEXT    NOT NULL DEFAULT '',
    note        TEXT    NOT NULL DEFAULT '',
    changed_at  TEXT    NOT NULL
);
"""


class ValidationError(ValueError):
    """Raised when input breaks a library rule. The message is safe to show users."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_path() -> Path:
    """The database file. Override with the CIVIC_DB_PATH environment variable."""
    return Path(os.environ.get("CIVIC_DB_PATH", DEFAULT_DB_PATH))


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(path) if path else db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    have = {r["name"] for r in conn.execute("PRAGMA table_info(agents)")}
    for column, sql in MIGRATIONS.items():
        if column not in have:
            conn.execute(sql)
    conn.commit()
    return conn


def _row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    record = dict(row)
    record["is_example"] = bool(record["is_example"])
    record["published"] = record["status"] == PUBLIC_STATUS
    return record


def _clean_url(url: str) -> str:
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValidationError("source_url must start with http:// or https://")
    if len(url) > 2000:
        raise ValidationError("source_url is too long")
    return url.rstrip("/")


# --------------------------------------------------------------------------- #
# Create
# --------------------------------------------------------------------------- #

def create_agent(
    conn: sqlite3.Connection,
    data: dict,
    *,
    origin: str,
    status: str = "submitted",
    is_example: bool = False,
    submitted_by: str = "",
) -> dict:
    """Add a new record to the review queue and return it.

    New records may only start as "discovered" or "submitted". Seed data is the
    one exception (origin="seed"), so the demo has published examples to show.
    """
    if origin not in ORIGINS:
        raise ValidationError(f"Unknown origin: {origin}")
    if status not in INTAKE_STATUSES and origin != "seed":
        raise ValidationError("New records must enter the review queue as 'discovered' or 'submitted'.")
    if status not in STATUSES:
        raise ValidationError(f"Unknown status: {status}")

    fields = {k: (str(data.get(k) or "").strip()) for k in EDITABLE_FIELDS}
    if not fields["name"]:
        raise ValidationError("name is required")
    if len(fields["name"]) > 200:
        raise ValidationError("name is too long (200 characters max)")
    fields["source_url"] = _clean_url(fields["source_url"])
    fields["license"] = fields["license"] or "Unknown"

    existing = conn.execute(
        "SELECT id, status FROM agents WHERE source_url = ?", (fields["source_url"],)
    ).fetchone()
    if existing:
        raise ValidationError(
            f"This source URL is already in the library (record #{existing['id']}, status: {existing['status']})."
        )

    now = _now()
    cur = conn.execute(
        f"""INSERT INTO agents ({", ".join(EDITABLE_FIELDS)}, status, origin, is_example,
                                submitted_by, created_at, updated_at)
            VALUES ({", ".join("?" for _ in EDITABLE_FIELDS)}, ?, ?, ?, ?, ?, ?)""",
        (*fields.values(), status, origin, int(is_example), submitted_by.strip()[:200], now, now),
    )
    agent_id = cur.lastrowid
    conn.execute(
        "INSERT INTO status_history (agent_id, old_status, new_status, changed_by, note, changed_at)"
        " VALUES (?, NULL, ?, ?, ?, ?)",
        (agent_id, status, submitted_by or origin, f"Created via {origin}", now),
    )
    conn.commit()
    return get_agent(conn, agent_id)


# --------------------------------------------------------------------------- #
# Read
# --------------------------------------------------------------------------- #

def get_agent(conn: sqlite3.Connection, agent_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
    return _row_to_dict(row)


def get_history(conn: sqlite3.Connection, agent_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM status_history WHERE agent_id = ? ORDER BY id", (agent_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def search_agents(
    conn: sqlite3.Connection,
    query: str = "",
    *,
    statuses: tuple[str, ...] | list[str] = (PUBLIC_STATUS,),
    category: str = "",
    origin: str = "",
    limit: int = 50,
) -> list[dict]:
    """Keyword search. By default only verified (published) records are searched."""
    bad = set(statuses) - set(STATUSES)
    if bad:
        raise ValidationError(f"Unknown status: {', '.join(sorted(bad))}")
    limit = max(1, min(int(limit), 200))

    sql = f"SELECT * FROM agents WHERE status IN ({', '.join('?' for _ in statuses)})"
    params: list = list(statuses)

    for word in (query or "").split():
        like = f"%{word}%"
        sql += (
            " AND (name LIKE ? OR description LIKE ? OR organization LIKE ? OR jurisdiction LIKE ?"
            " OR category LIKE ? OR risks LIKE ? OR evidence LIKE ?)"
        )
        params.extend([like] * 7)
    if category:
        sql += " AND category = ?"
        params.append(category)
    if origin:
        sql += " AND origin = ?"
        params.append(origin)

    sql += " ORDER BY is_example ASC, name COLLATE NOCASE LIMIT ?"
    params.append(limit)
    return [_row_to_dict(r) for r in conn.execute(sql, params).fetchall()]


def list_verified_agents(conn: sqlite3.Connection, limit: int = 200) -> list[dict]:
    return search_agents(conn, "", statuses=(PUBLIC_STATUS,), limit=limit)


def list_categories(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT category FROM agents WHERE status = ? AND category != '' ORDER BY category",
        (PUBLIC_STATUS,),
    ).fetchall()
    return [r["category"] for r in rows]


def status_counts(conn: sqlite3.Connection) -> dict[str, int]:
    counts = {s: 0 for s in STATUSES}
    for row in conn.execute("SELECT status, COUNT(*) AS n FROM agents GROUP BY status"):
        counts[row["status"]] = row["n"]
    return counts


# --------------------------------------------------------------------------- #
# Review (human-only actions)
# --------------------------------------------------------------------------- #

def set_status(
    conn: sqlite3.Connection,
    agent_id: int,
    new_status: str,
    *,
    reviewer: str,
    note: str = "",
) -> dict:
    """Move a record to a new status. This is the only way to publish a record.

    Only the web app's review page calls this. The MCP server never does.
    """
    if new_status not in STATUSES:
        raise ValidationError(f"Unknown status: {new_status}")
    reviewer = (reviewer or "").strip()
    if not reviewer:
        raise ValidationError("Reviewer name is required to change a status.")

    record = get_agent(conn, agent_id)
    if record is None:
        raise ValidationError(f"No record with id {agent_id}")

    if new_status == PUBLIC_STATUS:
        missing = [f for f in ("license", "risks", "human_oversight", "evidence")
                   if not record[f] or record[f] == "Unknown"]
        if missing:
            raise ValidationError(
                "Cannot verify yet. Fill in these fields first: " + ", ".join(f.replace("_", " ") for f in missing)
            )

    now = _now()
    updates = {"status": new_status, "updated_at": now, "reviewed_by": reviewer}
    if note:
        updates["reviewer_notes"] = note.strip()
    if new_status in ("verified", "archived", "needs_review"):
        updates["last_reviewed"] = date.today().isoformat()

    conn.execute(
        f"UPDATE agents SET {', '.join(f'{k} = ?' for k in updates)} WHERE id = ?",
        (*updates.values(), agent_id),
    )
    conn.execute(
        "INSERT INTO status_history (agent_id, old_status, new_status, changed_by, note, changed_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (agent_id, record["status"], new_status, reviewer, note.strip(), now),
    )
    conn.commit()
    return get_agent(conn, agent_id)


def update_fields(conn: sqlite3.Connection, agent_id: int, data: dict, *, reviewer: str) -> dict:
    """Let a reviewer fix or complete metadata. Does not change the status."""
    if get_agent(conn, agent_id) is None:
        raise ValidationError(f"No record with id {agent_id}")
    if not (reviewer or "").strip():
        raise ValidationError("Reviewer name is required to edit a record.")
    changes = {k: str(v).strip() for k, v in data.items() if k in EDITABLE_FIELDS and v is not None}
    if "source_url" in changes:
        changes["source_url"] = _clean_url(changes["source_url"])
    if "name" in changes and not changes["name"]:
        raise ValidationError("name is required")
    if not changes:
        return get_agent(conn, agent_id)
    changes["updated_at"] = _now()
    try:
        conn.execute(
            f"UPDATE agents SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?",
            (*changes.values(), agent_id),
        )
    except sqlite3.IntegrityError:
        raise ValidationError("Another record already uses that source URL.") from None
    conn.execute(
        "INSERT INTO status_history (agent_id, old_status, new_status, changed_by, note, changed_at)"
        " SELECT id, status, status, ?, ?, ? FROM agents WHERE id = ?",
        (reviewer.strip(), "Edited fields: " + ", ".join(k for k in changes if k != "updated_at"),
         changes["updated_at"], agent_id),
    )
    conn.commit()
    return get_agent(conn, agent_id)


def to_json(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)
