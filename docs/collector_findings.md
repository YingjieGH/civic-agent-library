# Is automatic collection reliable? First test (2026-12-28)

## What was tested
The collector searched the **npm package registry** with 8 phrases such as
"government chatbot", "city 311 ai" and "public sector ai agent", 25 results each.
GitHub search could not be tested from the cloud session (blocked there); run it on
your own computer to test it (see README).

Every result was then labeled by hand: *is this really an AI agent used by or built
for the public sector?* These are **preliminary labels by Claude**; a second person
should check them before the numbers are quoted anywhere.

Raw data: `reports/collector_report_20261228_084156.md` and
`reports/collector_labels_20261228_084156.csv` (labels included).

## Results

| Measure | Result |
|---|---|
| Results returned | 200 |
| Duplicates (same package found by several phrases) | 78 (39%) |
| Unique candidates | 122 |
| **Actually public-sector AI agents** | **2 (2%)**, plus 1 unsure |
| License filled in | 95% |
| Risks, human oversight, evidence filled in | 0% (sources never provide these) |

The two real finds: `@betanyc/nyc-311-mcp` (an MCP server for NYC 311 reporting)
and `pigeongov` (tools for U.S. government forms and benefits workflows).

### The keyword filter
The collector only keeps candidates with **both** a public-sector word (city,
311, benefits...) **and** an AI word (agent, chatbot, LLM...).

| Version | Kept | Real among kept (precision) | Real ones it missed |
|---|---|---|---|
| First run | 1 | 1 of 1 (100%) | 1 of 2 (`pigeongov` said "MCP server", not "AI") |
| After adding "MCP" as an AI word | 2 | 2 of 2 (100%) | 0 of 2 |

The filter threw away 119 irrelevant results (chatbot UI kits, fonts, city/timezone
lookup libraries...) without losing a real one, after one fix.

## What this means
1. **Raw search results are mostly noise.** Only 2% were what we want. Publishing
   automatically would fill the library with junk. The review queue is essential.
2. **A simple filter helps a lot** but was tuned on just 2 real examples. It will
   miss agents described in other words, and will let some junk through on
   bigger runs. Keep checking it with labeled samples.
3. **Automatic collection can find candidates, not trusted records.** It can fill
   in name, link, description and usually license. It can never fill in risks,
   human oversight or evidence; a person must research those.
4. **npm is a weak source** for this (it lists code libraries, not deployed
   government services). Better sources to try next: GitHub search, government
   AI use-case inventories, and a curated list of agency URLs (`--source urls`).

## How to repeat this test
```bash
python -m civic_library.collector --source github --dry-run
# open the new reports/collector_labels_*.csv, fill in human_label with yes/no/unsure
python -m civic_library.evaluate reports/collector_labels_<time>.csv
```
