"""Import official AI inventories (lists that governments publish themselves).

Unlike the keyword collector, these sources are already official records of
real public-sector AI. The question a reviewer still has to answer is:
"is this an AI *agent* (an assistant or system that acts or converses for
people), and is the agency-reported information enough to trust it?"

Every imported record is saved as "discovered". Nothing is published.
Agency-reported text is copied into the risks / human oversight / evidence
fields, always starting with "Agency-reported", so reviewers can tell it apart
from what they confirm themselves.

Usage
  python -m civic_library.importer us-federal-2025 path/to/2025_individually_reported_AI_use_cases.csv --dry-run
  python -m civic_library.importer us-federal-2025 path/to/file.csv --stages Deployed,Pilot --limit 50
  python -m civic_library.importer nyc-ll35 nyc_algorithmic_tools.csv --dry-run
  python -m civic_library.importer generic my_register.csv --map name=Title --map description=Purpose \\
      --map source_url=Link --jurisdiction "City of Example"

Get the federal file (free, public):
  git clone --depth 1 https://github.com/ombegov/2025-Federal-Agency-AI-Use-Case-Inventory.git
"""

from __future__ import annotations

import argparse
import csv
import random
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import db
from .collector import REPORT_DIR, normalize_url

FEDERAL_2025_URL = "https://github.com/ombegov/2025-Federal-Agency-AI-Use-Case-Inventory"
NYC_LL35_URL = "https://data.cityofnewyork.us/d/jaw4-yuem"

# Words that suggest an assistant / agent rather than, say, a forecasting model.
# Lessons from the first labeled sample (reports/import_labels_20261228_093927.csv):
# - plain "agents" usually meant border or law-enforcement agents, so only AI-type
#   agents count; - the agency's own "Agentic AI" label was wrong 3 times out of 5,
#   so it is no longer trusted on its own; - general assistants named after their
#   model (e.g. "Claude pilot ... answers to questions") were missed.
AGENT_PATTERNS = [
    r"(ai|virtual|digital|intelligent|software|autonomous|conversational) agents?", r"agentic",
    r"agentspace", r"chat ?bots?", r"virtual assistants?", r"assistants?", r"co-?pilots?",
    r"conversational", r"question[- ]answering", r"answers? (staff|employee|user|public|customer)",
    r"answers? to (user |their |general |staff )?questions",
    r"answering (user |their |general |staff )?questions", r"(llm|large language model)s?",
    r"gpt", r"chatgpt", r"claude", r"gemini", r"retrieval[- ]augmented", r"\brag\b",
    # Added after the NYC list: "staff ask general questions" (HELIX) and the NYC311 AI
    # voice pilot were only weak matches.
    r"ask(s|ing)? (general |any |their |staff )?questions", r"voice (call|calls|assistant|agent|bot)s?",
    r"voice[- ]?bots?",
]
_AGENT_RX = re.compile(r"(?<![a-z])(" + "|".join(AGENT_PATTERNS) + r")(?![a-z])", re.I)

# Signals that only say an AI *model* is used, not that people talk to it or it acts.
# In the labeled rows without ids (reports/import_labels_20261228_noid_rows.csv), matches
# with ONLY these signals were real agents 3 of 15 times (20%); matches with an
# interaction signal (chatbot, assistant, answers questions...) 53 of 58 times (91%).
_MODEL_ONLY = re.compile(r"^(llms?|large language models?|gpt|rag|retrieval[- ]augmented)$", re.I)


@dataclass
class Item:
    data: dict                    # fields for db.create_agent
    stage: str = ""
    kind: str = ""                # AI classification from the source
    signals: list[str] = field(default_factory=list)
    is_agent_guess: bool = False  # strong match: an interaction signal was found
    weak: bool = False            # only model signals (e.g. "uses an LLM")
    outcome: str = ""
    source_id: str = ""
    note: str = ""                # extra hint for reviewers (e.g. the agency's website)


def _clean(text: str, limit: int = 1500) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _join(parts: list[tuple[str, str]]) -> str:
    keep = [f"{label}: {_clean(value, 600)}" for label, value in parts
            if value and value.strip() and value.strip() not in ("[]", "nan")]
    return " | ".join(keep)


def _guess_agent(item: Item, text: str) -> None:
    found = sorted({m.group(0).lower() for m in _AGENT_RX.finditer(text)})
    item.signals = found
    item.is_agent_guess = any(not _MODEL_ONLY.match(sig) for sig in found)
    item.weak = bool(found) and not item.is_agent_guess


# --------------------------------------------------------------------------- #
# Profiles: one function per source format
# --------------------------------------------------------------------------- #

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def read_us_federal_2025(path: Path) -> list[Item]:
    items, used_ids = [], set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (r.get("is_withheld") or "").startswith("Yes"):
                continue  # agency withheld details; nothing useful to review
            if not (r.get("use_case_name") or "").strip():
                continue
            uid = (r.get("id") or "").strip()
            if not uid:
                # About 700 rows (e.g. some Department of Education ones) have no id.
                # Make a stable one from agency, bureau and name so they are not lost.
                base = "-".join(filter(None, [(r.get("agency") or "").strip(), _slug(r.get("agency_bureau") or ""),
                                              _slug(r["use_case_name"])]))
                uid, n = f"noid-{base}", 2
                while uid in used_ids:
                    uid, n = f"noid-{base}-{n}", n + 1
            used_ids.add(uid)
            org = r["agency_name"].strip()
            if (r.get("agency_bureau") or "").strip():
                org += f" ({r['agency_bureau'].strip()})"
            description = _clean(" ".join(filter(None, [
                r.get("problem_solved", ""),
                f"Outputs: {r['system_outputs']}" if r.get("system_outputs") else "",
                f"Benefits claimed by the agency: {r['benefits']}" if r.get("benefits") else "",
            ])))
            impact = r.get("is_high_impact", "")
            risks = _join([("Impact level", impact), ("Potential impacts", r.get("hi_potential_impacts", "")),
                           ("Uses PII", r.get("has_pii", ""))])
            oversight = _join([
                ("Fail-safe / human override", r.get("hi_failsafe_presence", "")),
                ("Appeal process", r.get("hi_appeal_process", "")),
                ("Staff training", r.get("hi_training_established", "")),
                ("Independent review", r.get("hi_independent_review", "")),
                ("Ongoing monitoring", r.get("hi_ongoing_monitoring", "")),
            ])
            evidence = _join([
                ("Pre-deployment testing", r.get("hi_testing_conducted", "")),
                ("Impact assessment", r.get("hi_assessment_completed", "")),
                ("Privacy impact assessment", r.get("pia_url", "")),
            ])
            prefix = "Agency-reported (2025 Federal AI Use Case Inventory). "
            code = (r.get("code_url") or "").strip()
            item = Item(
                data={
                    "name": _clean(r["use_case_name"], 200),
                    "description": description,
                    "organization": org,
                    "jurisdiction": "United States (federal)",
                    "category": (r.get("topic_area") or "").strip(),
                    # The inventory has no page per use case, so the record points to the
                    # inventory with the use case id; reviewers should replace it with a better link.
                    "source_url": code if code.startswith("http") else f"{FEDERAL_2025_URL}#{uid}",
                    "license": "",
                    "risks": prefix + risks if risks else "",
                    "human_oversight": prefix + oversight if oversight else "",
                    "evidence": prefix + evidence if evidence else "",
                    "deployment_stage": (r.get("development_stage") or "").strip(),
                },
                stage=(r.get("development_stage") or "").strip(),
                kind=(r.get("classification") or "").strip(),
                source_id=uid,
            )
            _guess_agent(item, f"{r['use_case_name']} {r.get('problem_solved', '')} {r.get('system_outputs', '')}")
            items.append(item)
    return items


def read_nyc_ll35(path: Path) -> list[Item]:
    """NYC Algorithmic Tools Compliance Report (Local Law 35 of 2022), NYC Open Data jaw4-yuem.

    Download (CSV or JSON both work):
      https://data.cityofnewyork.us/resource/jaw4-yuem.csv?$limit=50000
    The same tool appears once per reporting year; only the newest report is kept.
    """
    import json

    if path.suffix.lower() == ".json":
        rows = json.loads(path.read_text(encoding="utf-8"))
    else:
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))

    def val(r, k):
        v = str(r.get(k) or "").strip()
        return "" if v in ("NA", "Not specified", "None", "nan") else v

    latest: dict[tuple, dict] = {}
    for r in rows:
        if not val(r, "tool_name") or not val(r, "agency"):
            continue
        key = (val(r, "agency").lower(), val(r, "tool_name").lower())
        if key not in latest or val(r, "year") > val(latest[key], "year"):
            latest[key] = r

    items = []
    for (agency_key, tool_key), r in latest.items():
        year = val(r, "year")
        prefix = f"Agency-reported (NYC Algorithmic Tools Report {year}). "
        org = val(r, "agency") + (f" ({val(r, 'department')})" if val(r, "department") else "")
        description = _clean(" ".join(filter(None, [
            val(r, "tool_desc"),
            f"Purpose: {val(r, 'purpose_desc')}" if val(r, "purpose_desc") else "",
            f"Outputs: {val(r, 'data_output')}" if val(r, "data_output") else "",
        ])))
        risks = _join([("Who it affects", val(r, "population_type")),
                       ("Identifying information", val(r, "identifying_info")),
                       ("Data used", val(r, "data_input"))])
        oversight = _join([("Autonomy", val(r, "autonomy")), ("How often it runs", val(r, "frequency"))])
        vendor = _join([("Vendor", val(r, "vendor_name")), ("Vendor role", val(r, "vendor_type"))])
        uid = f"{_slug(agency_key)}-{_slug(tool_key)}"
        website = val(r, "website")
        item = Item(
            data={
                "name": _clean(val(r, "tool_name"), 200),
                "description": description,
                "organization": org,
                "jurisdiction": "New York City, NY",
                "category": val(r, "purpose_type"),
                "source_url": f"{NYC_LL35_URL}#{uid}",
                "license": "",
                "risks": prefix + risks if risks else "",
                "human_oversight": prefix + oversight if oversight else "",
                "evidence": "",  # the report lists no testing or evaluation
                "deployment_stage": f"In use (reported {year})" if year else "In use",
            },
            stage="",
            kind=val(r, "analysis_type") or val(r, "computation_type"),
            source_id=uid,
            note=" ".join(filter(None, [f"Agency website: {website}." if website.startswith("http") else "",
                                        f"{vendor}." if vendor else ""])),
        )
        _guess_agent(item, f"{val(r, 'tool_name')} {val(r, 'tool_desc')} {val(r, 'purpose_desc')} {val(r, 'data_output')}")
        items.append(item)
    return items


def read_generic(path: Path, mapping: dict[str, str], jurisdiction: str) -> list[Item]:
    """Any CSV register: --map our_field=Their Column."""
    items = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            data = {ours: _clean(r.get(theirs, "")) for ours, theirs in mapping.items()}
            if not data.get("name") or not data.get("source_url"):
                continue
            data.setdefault("jurisdiction", jurisdiction)
            for k in ("risks", "human_oversight", "evidence"):
                if data.get(k):
                    data[k] = "Agency-reported. " + data[k]
            item = Item(data=data, stage=data.get("deployment_stage", ""), source_id=data["source_url"])
            _guess_agent(item, f"{data.get('name', '')} {data.get('description', '')}")
            items.append(item)
    return items


# --------------------------------------------------------------------------- #
# Save + report
# --------------------------------------------------------------------------- #

def save(conn, items: list[Item], *, only_agents: bool, stages: set[str] | None, limit: int | None,
         dry_run: bool, source_name: str, include_weak: bool = False) -> None:
    existing = {normalize_url(r["source_url"]) for r in conn.execute("SELECT source_url FROM agents")}
    added = 0
    for it in items:
        key = normalize_url(it.data["source_url"])
        if stages and it.stage not in stages:
            it.outcome = "skipped_stage"
        elif only_agents and not (it.is_agent_guess or (include_weak and it.weak)):
            it.outcome = "not_agent"
        elif key in existing:
            it.outcome = "already_in_library"
        elif limit is not None and added >= limit:
            it.outcome = "over_limit"
        elif dry_run:
            it.outcome = "would_add"
            added += 1
        else:
            try:
                rec = db.create_agent(conn, it.data, origin="collector", status="discovered",
                                      submitted_by=f"importer:{source_name}")
            except db.ValidationError as exc:
                it.outcome = f"error: {exc}"
                continue
            note = (f"Imported from {source_name} (id {it.source_id}). AI type: {it.kind or 'not stated'}. "
                    f"Stage: {it.stage or it.data.get('deployment_stage') or 'not stated'}. "
                    f"Agent signals: {', '.join(it.signals) or 'none'}"
                    f"{' (weak: only says an AI model is used)' if it.weak else ''}. "
                    f"{it.note + ' ' if it.note else ''}"
                    "Check: is this really an AI agent? Is the agency-reported information enough?")
            conn.execute("UPDATE agents SET reviewer_notes = ? WHERE id = ?", (note, rec["id"]))
            conn.commit()
            existing.add(key)
            it.outcome = "added"
            added += 1


def write_reports(items: list[Item], source_name: str, args, sample_size: int = 60) -> tuple[Path, Path]:
    """Report plus a labeling sheet. Use a new --seed to get a fresh sample for a fair re-test."""
    REPORT_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    md, sheet = REPORT_DIR / f"import_report_{stamp}.md", REPORT_DIR / f"import_labels_{stamp}.csv"

    from collections import Counter
    n = len(items)
    in_stage = [i for i in items if not args.stages or i.stage in args.stages]
    guessed = [i for i in in_stage if i.is_agent_guess]
    outcomes = Counter(i.outcome for i in items)
    kinds = Counter(i.kind or "(not stated)" for i in in_stage)

    def pct(a, b):
        return f"{100 * a / b:.0f}%" if b else "n/a"

    def filled(field_name, group):
        return sum(bool(i.data.get(field_name)) for i in group)

    lines = [
        f"# Import report: {source_name} ({stamp})", "",
        f"- File: `{Path(args.file).name}`",
        f"- Stages included: {', '.join(sorted(args.stages)) if args.stages else 'all'}",
        f"- Mode: {'dry run (nothing saved)' if args.dry_run else 'saved as discovered'}", "",
        "| Measure | Count | Share |", "|---|---|---|",
        f"| Use cases in file (after removing withheld ones) | {n} | |",
        f"| In the chosen stages | {len(in_stage)} | {pct(len(in_stage), n)} |",
        f"| Look like agents (strong match) | {len(guessed)} | {pct(len(guessed), len(in_stage))} of chosen stages |",
        f"| Only mention an AI model (weak match; skipped unless --include-weak) | {sum(i.weak for i in in_stage)} | |",
        f"| Added / would add | {outcomes['added'] + outcomes['would_add']} | |",
        f"| Already in library | {outcomes['already_in_library']} | |",
        f"| Not added because of --limit | {outcomes['over_limit']} | |", "",
        "### How complete is the agency-reported information? (filter matches)", "",
        "| Field | Filled in | Share |", "|---|---|---|",
    ]
    def has(i, label):
        return any(label in (i.data.get(k) or "") for k in ("risks", "human_oversight", "evidence"))

    if args.profile == "us-federal-2025":
        checks = [("Description", lambda i: bool(i.data.get("description"))),
                  ("Impact level stated", lambda i: has(i, "Impact level")),
                  ("Potential impacts described", lambda i: has(i, "Potential impacts")),
                  ("Any human oversight detail", lambda i: bool(i.data.get("human_oversight"))),
                  ("Any testing or assessment evidence", lambda i: has(i, "testing") or has(i, "assessment")),
                  ("Link to source code", lambda i: not i.data["source_url"].startswith(FEDERAL_2025_URL))]
    elif args.profile == "nyc-ll35":
        checks = [("Description", lambda i: bool(i.data.get("description"))),
                  ("Who it affects or data used", lambda i: bool(i.data.get("risks"))),
                  ("Autonomy level (the only oversight detail in this report)", lambda i: has(i, "Autonomy")),
                  ("Testing or evaluation evidence (not collected by this report)", lambda i: bool(i.data.get("evidence"))),
                  ("Agency website given", lambda i: "Agency website" in i.note)]
    else:
        checks = [(f.replace("_", " ").capitalize(), lambda i, f=f: bool(i.data.get(f)))
                  for f in ("description", "risks", "human_oversight", "evidence")]
    for label, test in checks:
        n_ = sum(test(i) for i in guessed)
        lines.append(f"| {label} | {n_} | {pct(n_, len(guessed))} |")
    lines += ["", "### AI type reported by agencies (chosen stages)", "",
              "| AI type | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in kinds.most_common()]
    lines += ["", "## Labeling sheet", "",
              f"`{sheet.name}` holds a random sample of {sample_size // 2} filter matches and "
              f"{sample_size // 2} non-matches. Label each yes / no / unsure (is it an AI agent?) and run:",
              "", f"    python -m civic_library.evaluate reports/{sheet.name}", ""]
    md.write_text("\n".join(lines))

    rng = random.Random(args.seed)  # same seed + same file = same sample
    others = [i for i in in_stage if not i.is_agent_guess]
    sample = (rng.sample(guessed, min(len(guessed), sample_size // 2))
              + rng.sample(others, min(len(others), sample_size // 2)))
    with sheet.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "source_id", "name", "organization", "ai_type", "stage", "description",
                    "agent_signals", "passed_filter", "human_label (yes/no/unsure)", "human_note"])
        for i in sample:
            w.writerow([source_name, i.source_id, i.data["name"], i.data.get("organization", ""), i.kind,
                        i.stage, i.data.get("description", "")[:400], "; ".join(i.signals),
                        "yes" if i.is_agent_guess else "no", "", ""])
    return md, sheet


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("profile", choices=["us-federal-2025", "nyc-ll35", "generic"])
    ap.add_argument("file", help="CSV file to import")
    ap.add_argument("--stages", default=None,
                    help="Comma-separated stages to include, or 'all'. Default: Deployed,Pilot for "
                         "us-federal-2025; all for generic unless you map deployment_stage")
    ap.add_argument("--all-ai", action="store_true", help="Import every use case, not only agent-like ones")
    ap.add_argument("--include-weak", action="store_true",
                    help="Also import weak matches that only mention an AI model (about 1 in 5 are agents)")
    ap.add_argument("--limit", type=int, help="Add at most this many records")
    ap.add_argument("--dry-run", action="store_true", help="Report only; save nothing")
    ap.add_argument("--map", action="append", default=[], help="generic: our_field=Their Column")
    ap.add_argument("--jurisdiction", default="", help="generic: jurisdiction for every row")
    ap.add_argument("--source-name", default="", help="Name used in notes and reports")
    ap.add_argument("--seed", type=int, default=42, help="Random seed for the labeling sample")
    args = ap.parse_args(argv)
    mapping = dict(m.split("=", 1) for m in args.map)
    if args.stages is None:
        has_stages = args.profile == "us-federal-2025" or "deployment_stage" in mapping
        args.stages = "Deployed,Pilot" if has_stages else "all"
    args.stages = None if args.stages.lower() == "all" else {s.strip() for s in args.stages.split(",") if s.strip()}

    path = Path(args.file)
    if args.profile == "us-federal-2025":
        items, name = read_us_federal_2025(path), args.source_name or "2025 Federal AI Use Case Inventory"
    elif args.profile == "nyc-ll35":
        items, name = read_nyc_ll35(path), args.source_name or "NYC Algorithmic Tools Report"
    else:
        if "name" not in mapping or "source_url" not in mapping:
            ap.error("generic needs at least --map name=... and --map source_url=...")
        items, name = read_generic(path, mapping, args.jurisdiction), args.source_name or path.stem

    conn = db.connect()
    save(conn, items, only_agents=not args.all_ai, stages=args.stages, limit=args.limit,
         dry_run=args.dry_run, source_name=name, include_weak=args.include_weak)
    conn.close()
    md, sheet = write_reports(items, name, args)
    done = sum(i.outcome in ("added", "would_add") for i in items)
    print(f"{len(items)} use cases read; {done} {'would be added' if args.dry_run else 'added'} as 'discovered'.")
    print(f"Report: {md}\nLabels: {sheet}")


if __name__ == "__main__":
    main()
