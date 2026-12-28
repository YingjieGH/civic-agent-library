# Official inventories vs. keyword search (2026-12-28)

## Short answer
Importing an **official government inventory** is far more reliable than searching
code sites.

| Source | Agent-like picks | Picks that were real agents (hand-checked) |
|---|---|---|
| npm keyword search | 122 results | 2 of 122 (2%) |
| **2025 U.S. Federal AI Use Case Inventory** | 184 (deployed or pilot) | **90 of 97 checked (93%)** |
| **NYC Algorithmic Tools Report** (Local Law 35) | 16 of 128 tools | **14 of 16 (88%)**, all 128 checked |
| San José | not imported yet | the city's website refuses automated downloads (see below) |

The catch: governments rarely report what this library cares about most. Only **17%**
of the federal picks include any human-oversight detail and **26%** any testing or
assessment evidence. NYC's report gives an autonomy level but collects no testing or
evaluation evidence at all. A reviewer still has to research those before verifying.

All labels are **preliminary labels by Claude**. A second person should check them
before these numbers are quoted.

## The source
- **2025 Federal Agency AI Use Case Inventory**, published by the U.S. Office of
  Management and Budget: https://github.com/ombegov/2025-Federal-Agency-AI-Use-Case-Inventory
- File used: `Data/2025_individually_reported_AI_use_cases.csv` (3,611 use cases).
  24 marked as withheld and 1 with no name were skipped, leaving 3,586.
- 704 rows (for example many Department of Education and HHS rows) have **no use-case
  id**. The importer gives them a stable id made from agency, bureau and name, so real
  agents such as Federal Student Aid's **Aidan** chatbot are not lost. (An early version
  of the importer silently skipped all of them; found and fixed during this test.)
- No license file was found in the repository. The data is described as the agencies'
  publicly releasable inventories.

## What was imported

| Step | Count |
|---|---|
| Use cases in the file (after skipping withheld ones) | 3,586 |
| Deployed or in pilot | 1,467 |
| **Strong match**: mentions a chatbot, assistant, copilot, question answering or AI agent | **184 (13%)** |
| Weak match: only says an AI model is used ("uses an LLM"); skipped unless `--include-weak` | 59 |
| Added to the demo review queue as "discovered" | 183 (two shared one code link) |

What agencies reported about the 184 strong matches:

| Information | Present |
|---|---|
| Description of purpose and outputs | 100% |
| Impact level (high-impact or not) | 95% |
| Potential impacts described | 12% |
| Any human-oversight detail (fail-safe, appeal, training, monitoring) | 17% |
| Any testing or impact-assessment evidence | 26% |
| Link to source code | 4% |

## How the "is it an agent?" filter was checked

**Labeling rule:** is this an AI assistant or agent that answers or acts for staff or
the public? Chatbots, question-answering tools and coding copilots count. Prediction
models, image analysis, document classification and plain automation don't.

| Round | Rows checked | Result |
|---|---|---|
| 1. First filter | 30 picks + 30 rejects | 20 of 27 picks were agents (74%); missed 1 of 21 |
| 2. Improved filter, fresh sample it had never seen | 24 picks + 28 rejects | 21 of 22 picks were agents (95%); missed 0 |
| 3. All 80 agent-like rows that had no id | 80 | Picks with an interaction word: 53 of 58 agents (91%). Picks with **only** a model word ("LLM"): 3 of 15 (20%) |
| Final filter, all labeled rows above | 117 decided picks | **Strong: 90 of 97 (93%)**. Weak: 8 of 20 (40%) |

(Rows labeled "unsure" are left out of these counts. Round 1 rows were also used to
improve the filter, so the final all-rows figure is slightly optimistic; rounds 2 and 3
are the fair tests.)

What each round taught us, and what was changed:
1. **"agents" often meant people.** "Border agents" and "officers and agents" made
   license-plate and translation tools look like AI agents. Now only AI-type agents
   count ("AI agent", "virtual agent", "agentic").
2. **Agencies' own "Agentic AI" label was unreliable.** It was wrong for 3 of 5
   sampled records (a training platform, a design tool, a report automation), so it
   no longer counts on its own.
3. **General assistants named after their model were missed** ("Claude pilot ...
   general answers to questions"). Model names and "answers questions" now count.
4. **"Uses an LLM" is not enough.** Many of those are research uses (screening
   literature, classifying grants, early-warning news analysis). They became the
   optional "weak" tier.

Limits:
- Only 28 rejected rows were checked in round 2, so some real agents among the
  ~1,200 rejected deployed/pilot rows may still be missed.
- Skipping the weak tier misses roughly 8 of every 100 real agents.
- Borderline picks exist (a database query tool with an LLM summary, a screen-reader
  "assistant"). The review queue is where those get decided. One clear false positive
  in the demo queue: "License Plate Capture and Analysis" mentions an LLM but is an
  investigation tool. A reviewer would archive it.

## NYC Algorithmic Tools Report (Local Law 35 of 2022)

- **Source:** NYC Office of Technology and Innovation, published on NYC Open Data as
  dataset `jaw4-yuem` ("Algorithmic Tools Compliance Report"):
  https://data.cityofnewyork.us/d/jaw4-yuem. Download as CSV:
  `https://data.cityofnewyork.us/resource/jaw4-yuem.csv?$limit=50000`
  (the older `rows.csv?accessType=DOWNLOAD` link has been retired).
- **What's in it:** 218 entries for report years 2022 to 2025. Many tools appear once per
  year, so the importer keeps only the newest report of each tool: **128 tools** from
  30+ agencies.
- **Mostly not agents:** most are prediction models (child-welfare risk scores, EMS
  dispatch suggestions), genome-analysis software, facial recognition, captioning and
  translation. That's expected: the law covers every algorithmic tool, not just AI agents.

| Step | Count |
|---|---|
| Tools after keeping the newest report of each | 128 |
| Strong match | 16 |
| Real agents among them (all 128 checked by hand) | **14 (88%)**; none missed |

The 14 agents include the **MyCity Chatbot** (public, for residents and businesses), the
**NYC311 AI Voice Pilot** (phone calls from residents, reported 2024), the **DYCD Virtual
Assistant Chatbot**, NYC Public Schools' **Eureka!** chatbot and **Algebra Teaching
Assistant**, the health department's **HELIX**, and staff use of ChatGPT and Microsoft
Copilot in several agencies. The two wrong picks: Google Gemini used once to make an app
icon, and "Voice to Vision" (an archive of community comments summarized with LLMs).

What NYC's report says about the 16 picks: who the tool affects and what data it uses
(100%), an **autonomy level** such as "Supervised" or "Informative" (88%, the report's
only oversight detail), an agency website (31%), and **no testing or evaluation
evidence** (the report doesn't ask for it).

Filter change made for NYC: "staff ask general questions" (HELIX) and "voice call
solution" (NYC311) now count as strong signals. Re-scoring every labeled federal row
showed no change there, so the federal results above still hold. The NYC result is
slightly optimistic because the change was made after seeing these rows.

**Import it yourself:**
```bash
curl -o nyc_algorithmic_tools.csv 'https://data.cityofnewyork.us/resource/jaw4-yuem.csv?$limit=50000'
python -m civic_library.importer nyc-ll35 nyc_algorithmic_tools.csv --dry-run
```

## San José: not imported yet
San José's website (www.sanjoseca.gov) answered automated requests with "403 Forbidden",
and its open-data portal (data.sanjoseca.gov) has no AI or algorithm dataset. We don't
work around a site's blocks, so the list hasn't been read. To add it: open the city's AI
inventory or algorithm register page in your browser, download or copy its table into a
spreadsheet, save it as CSV, and import it with the `generic` profile (README section 7),
or send the file to Claude to map its columns.

## How imported records look in the library
- Status **discovered**, came from **Collector / importer**, with the deployment stage.
- Agency text is copied into risks, human oversight and evidence, always starting with
  **"Agency-reported (2025 Federal AI Use Case Inventory)"**, so reviewers can tell it
  apart from what they checked themselves. The review page shows a reminder.
- A note shows the inventory id, AI type, stage, and which words made the filter pick
  it (marked "weak" when only a model was mentioned).
- The source link points to the inventory with the use-case id (e.g. `...#DHS-2666`),
  or to the code repository when the agency gave one. Reviewers should replace it with
  the agency's own page when they find one.

## How to repeat this
```bash
git clone --depth 1 https://github.com/ombegov/2025-Federal-Agency-AI-Use-Case-Inventory.git
python -m civic_library.importer us-federal-2025 \
  2025-Federal-Agency-AI-Use-Case-Inventory/Data/2025_individually_reported_AI_use_cases.csv --dry-run
```
Files: `reports/import_report_20261228_093927.md` + labels (round 1),
`reports/import_report_20261228_094020.md` + labels (round 2),
`reports/import_labels_20261228_noid_rows.csv` (round 3),
`reports/import_report_20261228_162505.md` (final federal import numbers),
`reports/import_report_20261228_162523.md` and `reports/import_labels_20261228_nyc_all.csv` (NYC).
