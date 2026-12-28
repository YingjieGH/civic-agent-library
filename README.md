# Civic Agent Library

A local prototype of a **reviewed catalog of AI agents used in the public sector**.

- **Search** published agents in a web app.
- **Submit** an agent or source URL through a form.
- **Review** every new record before it is published.
- **Connect AI assistants** (Claude Code, Claude Desktop) through an **MCP server** that uses the same database.

> **Nothing is published automatically.** Records from the web form, the MCP server, or a future
> collector enter the review queue as `submitted` or `discovered`. Only a person using the review
> page can mark a record `verified`, and only verified records appear in search.

![Search page](docs/screenshots/1-search.png)

---

## How it fits together

```
 Web browser ──► app.py (Flask web app) ──┐
                                          ├──► civic_library/db.py ──► data/civic_agents.db (SQLite)
 Claude ───────► mcp_server.py (MCP) ─────┘
```

Both programs go through `civic_library/db.py`, so the same rules apply no matter how a record arrives.

### Review statuses

| Status | Meaning | Shown in public search? |
|---|---|---|
| `discovered` | Found automatically (for example by a collector). Not checked yet. | No |
| `submitted` | Sent in by a person through the web form or the MCP `submit_agent` tool. | No |
| `needs_review` | A reviewer looked at it and needs more information. | No |
| `verified` | A reviewer checked the source, license, risks, human oversight and evidence. | **Yes** |
| `archived` | No longer listed (retired, duplicate, out of scope). | No |

Rules the code enforces (see `tests/test_library.py`):

- New records can only start as `discovered` or `submitted`.
- Changing a status needs a reviewer name. Every change is saved in a history table.
- A record can only become `verified` when **license, risks, human oversight and evidence** are filled in.
- The same source URL can't be added twice.
- The MCP server has no tool that can verify or publish.

### Record fields

`name`, `description`, `organization`, `jurisdiction`, `category`, **`source_url`**, **`license`**,
**`last_reviewed`**, **`risks`**, **`human_oversight`**, **`evidence`**, `deployment_stage`, `status`, `origin`
(seed / web_form / mcp / collector), `is_example`, `submitted_by`, `reviewed_by`, `reviewer_notes`,
`created_at`, `updated_at`.

### Example data

The database starts with **five fictional records**. Each one has `[EXAMPLE]` in its name,
`is_example = true`, an "Example data" badge in the web app, and a source URL on `example.org`.
Three are verified, one needs review and one is discovered, so every part of the app has something to show.

---

## 1. Install (once)

You need **Python 3.10 or newer**. Check with `python3 --version` (Windows: `python --version`).

```bash
git clone https://github.com/YingjieGH/civic-agent-library.git
cd civic-agent-library
```

Create a virtual environment (a private folder for this project's packages) and install:

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell)**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Each time you open a new terminal, run the `activate` line again before the commands below.

---

## 2. Run the web app

```bash
python app.py
```

Open **http://127.0.0.1:8000**. The first run creates `data/civic_agents.db` and adds the five examples.
Stop the app with **Ctrl+C**.

| Page | What to try |
|---|---|
| `/` Search | Search "permit" or "311". Only the three verified examples appear. |
| `/submit` | Submit any agent. You'll see it was saved to the review queue. |
| `/review` | Your submission is listed. Search on `/` doesn't show it. |
| `/review/<id>` | Try to mark it Verified: it's refused until the trust fields are filled in. Fill them in, save, then verify. Now it appears in search. |

The review queue has a search box and a **Came from** filter (web form, MCP, collector/importer,
example data), so large imports stay manageable.

### Reviewer password (optional, recommended before sharing)

By default the review pages have no password, which is fine while the app only listens on your
own computer (127.0.0.1). To require one:

```bash
REVIEW_PASSWORD="choose-a-long-password" python app.py
```

Public pages (search, agent pages, submit form) stay open; `/review` asks for the password.
Every form also carries a hidden security token, so other websites can't submit forms to your
app on your behalf (CSRF protection).

Start over with a fresh database: `python -m civic_library.seed --reset`

---

## 3. The MCP server

**MCP (Model Context Protocol)** is a standard way for AI assistants to call functions in your
program. Those functions are called **tools**. `mcp_server.py` offers four:

| Tool | Inputs | What it returns |
|---|---|---|
| `search_agents` | `query`, optional `category`, `limit` | Verified records matching every word in the query |
| `get_agent` | `agent_id` | One full record. Unverified records include `published: false` and a warning. |
| `submit_agent` | `name`, `source_url`, optional other fields | Saves to the review queue as `submitted`. Never published. |
| `list_verified_agents` | optional `limit` | All verified records |

Start the server:

```bash
python mcp_server.py
```

It will look like nothing is happening. That's normal: the server is waiting for an MCP client
to talk to it through stdin/stdout ("stdio transport"). Press **Ctrl+C** to stop it. You usually
don't start it by hand; the client (below) starts it for you.

---

## 4. Test each MCP tool

### Option A: Test script (quickest)

```bash
python scripts/try_mcp_tools.py
```

This starts the server, lists its tools, and calls each one: `search_agents("permit")`,
`list_verified_agents()`, `get_agent(1)`, `submit_agent(...)`, then searches again to show the
submission is **not** published. Run it a second time and `submit_agent` returns
`"accepted": false` because the URL is already in the library. That's the duplicate check working.

### Option B: MCP Inspector (visual, click each tool)

Needs [Node.js](https://nodejs.org). Run from the project folder with the virtual environment active:

```bash
npx @modelcontextprotocol/inspector python mcp_server.py
```

A browser page opens. Click **Connect**, then **Tools → List Tools**, pick a tool, fill in the inputs and click **Run Tool**. Suggested checks:

1. `list_verified_agents` → 3 results, all `is_example: true`
2. `search_agents` with `query = 311` → 1 result
3. `get_agent` with `agent_id = 4` → `published: false` with a warning
4. `submit_agent` with a name and `https://example.org/my-test` → `accepted: true, status: submitted`
5. `search_agents` for your test name → 0 results (waiting for review)
6. Verify it on the web app's `/review` page, then search again → found

### Option C: Use it from Claude Code

From the project folder (use the full path to the virtual environment's Python):

**macOS / Linux**
```bash
claude mcp add civic-agents -- "$(pwd)/.venv/bin/python" "$(pwd)/mcp_server.py"
```

**Windows (PowerShell)**
```powershell
claude mcp add civic-agents -- "$PWD\.venv\Scripts\python.exe" "$PWD\mcp_server.py"
```

Then start `claude` and ask, for example:

- "Use civic-agents to list the verified agents."
- "Search civic-agents for permitting tools and tell me their risks."
- "Submit https://example.org/demo-agent to civic-agents as 'Demo Agent'."

Type `/mcp` inside Claude Code to see whether the server is connected.

### Option D: Use it from Claude Desktop

Open **Settings → Developer → Edit Config** and add (replace the paths with your own full paths):

```json
{
  "mcpServers": {
    "civic-agents": {
      "command": "/full/path/to/civic-agent-library/.venv/bin/python",
      "args": ["/full/path/to/civic-agent-library/mcp_server.py"]
    }
  }
}
```

Restart Claude Desktop. The tools appear under the tools (🔨) menu.

---

## 5. Run the automated tests

```bash
python -m pytest -q
```

The tests check the review rules: examples are labeled, new records can't start as verified,
submissions stay out of search, verification needs complete fields and a reviewer, and the MCP
server has no publish tool.

## 6. Automatic collector (finds candidates, never publishes)

The collector searches online sources for possible public-sector AI agents and adds
them to the review queue as **discovered**. It cannot publish anything.

```bash
# Try it first without saving anything
python -m civic_library.collector --source github --dry-run

# Save results to the review queue as "discovered"
python -m civic_library.collector --source github

# Other sources: npm packages, or your own list of links (one URL per line)
python -m civic_library.collector --source npm
python -m civic_library.collector --source urls --urls-file my_links.txt --check-links
```

Useful options: `--query "your phrase"` (repeatable), `--per-query 20`, `--check-links`.
GitHub allows 10 searches a minute without signing in, so the default 8 phrases take about a minute.

Each run writes a report and a labeling sheet to `reports/`. To measure how reliable
the collector is, open the `collector_labels_*.csv` sheet, write **yes / no / unsure** in
the `human_label` column for each row, then run:

```bash
python -m civic_library.evaluate reports/collector_labels_<time>.csv
```

First test results: [docs/collector_findings.md](docs/collector_findings.md).
Short version: only 2% of raw search results were real public-sector AI agents, which
is why every collected record must go through human review.

---

## 7. Import official AI inventories (best source)

Governments publish lists of the AI they use. These are far more reliable than searching code
sites: in the first tests, **93% (federal) and 88% (NYC) of the importer's picks were real AI
agents**, versus 2% of npm search results. Details: [docs/inventory_findings.md](docs/inventory_findings.md).

**U.S. Federal AI Use Case Inventory (2025)**, about 3,600 use cases from federal agencies:

```bash
git clone --depth 1 https://github.com/ombegov/2025-Federal-Agency-AI-Use-Case-Inventory.git
```
```bash
python -m civic_library.importer us-federal-2025 2025-Federal-Agency-AI-Use-Case-Inventory/Data/2025_individually_reported_AI_use_cases.csv --dry-run
```

Remove `--dry-run` to add the matches to the review queue as **discovered**. Useful options:

| Option | What it does |
|---|---|
| `--stages Deployed,Pilot` | Which stages to include (default). Use `all` for every stage. |
| `--limit 25` | Add at most 25 records (try a small batch first). |
| `--include-weak` | Also add records that only say "uses an LLM" (about 2 in 5 are agents). |
| `--all-ai` | Add every AI use case, not only agent-like ones. |
| `--seed 7` | Draw a different random labeling sample. |

**NYC Algorithmic Tools Report** (Local Law 35), about 130 tools used by city agencies:

```bash
curl -o nyc_algorithmic_tools.csv 'https://data.cityofnewyork.us/resource/jaw4-yuem.csv?$limit=50000'
```
```bash
python -m civic_library.importer nyc-ll35 nyc_algorithmic_tools.csv --dry-run
```

It keeps only the newest report of each tool. In the first test, 14 of its 16 picks were real
agents, including the MyCity Chatbot and the NYC311 AI Voice Pilot.

**San José:** the city's website blocks automated downloads, so save its AI inventory table as a
CSV from your browser and use the `generic` profile below.

Imported records keep the agency's own words about risks, oversight and testing, marked
**"Agency-reported"**, so reviewers can tell them apart from what they confirmed.

**Any other register** (a city, state or country list exported as CSV): map its columns to ours.

```bash
python -m civic_library.importer generic city_register.csv --map name="System name" --map description=Purpose --map source_url=Link --map organization=Department --jurisdiction "City of Example"
```

Each run writes a report and a labeling sheet to `reports/`, like the collector. Check reliability
with `python -m civic_library.evaluate reports/import_labels_<time>.csv`.

---

## 8. Shareable snapshot page

`scripts/export_snapshot.py` turns the **verified** records into one self-contained web page
(`docs/artifact/index.html`) that you can open in any browser or share. Nothing from the review
queue is exported, only status counts.

```bash
python scripts/export_snapshot.py
open docs/artifact/index.html
```

---

## Project layout

```
app.py                    Web app (Flask)
mcp_server.py             MCP server with the four tools
civic_library/db.py       Database schema and all rules (shared)
civic_library/seed.py     The five example records
civic_library/collector.py  Automatic collector (GitHub, npm, URL lists)
civic_library/importer.py   Importer for official AI inventories
civic_library/evaluate.py   Reliability check from human labels
reports/                  Collector reports and labeling sheets
templates/, static/       Web pages and styles
docs/                     Findings, screenshots and the snapshot page
scripts/try_mcp_tools.py  Calls every MCP tool once
scripts/export_snapshot.py  Builds the shareable page of verified agents
tests/test_library.py     Automated tests
data/civic_agents.db      Created on first run (not committed)
```

Settings (optional environment variables):

- `CIVIC_DB_PATH` – use a different database file
- `PORT` – web app port (default 8000)
- `REVIEW_PASSWORD` – require a password for the review pages
- `FLASK_SECRET_KEY` – keeps reviewers signed in across restarts (otherwise a random key is made at each start)

## Not done yet

- Public hosting (the app is built to run on your own computer)
- Separate accounts per reviewer (there is one shared reviewer password)
- More inventory profiles (e.g. a city register) once we pick which ones matter most
