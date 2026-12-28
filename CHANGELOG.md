# Changelog

## 2026-12-28 (afternoon)
- **NYC importer profile** (`nyc-ll35`) for the NYC Algorithmic Tools Report (Local Law 35):
  keeps the newest report of each tool; 14 of 16 picks were real agents (all 128 tools checked).
- Filter now also counts "ask general questions" and "voice call" assistants (found via NYC).
- Import reports use completeness checks that fit each source.
- San José: not imported; its website refuses automated downloads. Documented a manual path.

## 2026-12-28 (overnight)
- **Official inventory importer** (`civic_library/importer.py`): imports the 2025 U.S. Federal
  AI Use Case Inventory, or any CSV register with `--map`. Picks agent-like systems
  (93% precision on hand-checked rows), saves them as `discovered`, and keeps the agency's
  own risk, oversight and testing text marked "Agency-reported". Findings:
  `docs/inventory_findings.md`.
- **Deployment stage** field (Idea, Pilot, Deployed, Retired...). Older database files
  are upgraded automatically.
- **Review queue**: search box and a "Came from" filter; review page shows import notes.
- **Security**: optional `REVIEW_PASSWORD` for review pages, CSRF tokens on every form,
  random session key by default.
- **Fixes**: status tabs were nearly unreadable (header link colour leaked into them);
  URL cleanup dropped `#fragments`, which made inventory records look like duplicates;
  704 federal rows without an id were being skipped.
- **Snapshot page** now compares sources: npm search 2% vs. federal inventory 93%.
- Tests: 25 (was 20).

## 2026-12-28
- Automatic collector (GitHub, npm, URL lists) with reliability evaluation.
- Shareable snapshot page of verified agents.

## 2026-12-26
- First version: SQLite database, web app with review queue, MCP server with four tools,
  five example records, tests and README.
