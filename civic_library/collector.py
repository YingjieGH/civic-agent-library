"""Automatic collector: finds candidate public-sector AI agents online.

Everything it finds is saved as status "discovered". It can never publish.
A human must review each record on the web app's review page.

Sources
  github  GitHub repository search   (works from a normal home/school network)
  npm     npm package registry search
  urls    your own list of URLs, one per line, in a text file

Examples
  python -m civic_library.collector --source github --dry-run
  python -m civic_library.collector --source github --source npm
  python -m civic_library.collector --source urls --urls-file my_links.txt --check-links

Each run writes two files to reports/:
  collector_report_<time>.md    what was found, and how reliable it looked
  collector_labels_<time>.csv   one row per candidate, for a person to label
                                (then: python -m civic_library.evaluate <csv>)
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from . import db

USER_AGENT = "civic-agent-library-collector/0.1 (prototype)"
REPORT_DIR = Path(__file__).resolve().parent.parent / "reports"

DEFAULT_QUERIES = [
    "government chatbot",
    "city 311 ai",
    "public sector ai agent",
    "permit assistant llm",
    "benefits eligibility chatbot",
    "civic tech llm",
    "public records ai",
    "municipal ai assistant",
]

# Words that suggest a public-sector use. Matched as whole words / word starts.
PUBLIC_TERMS = [
    "government", "gov", "govt", "city", "county", "municipal", "municipality", "state agency",
    "federal", "public sector", "public service", "civic", "311", "permit", "permits", "zoning",
    "benefits", "snap", "medicaid", "unemployment", "dmv", "court", "courts", "public records",
    "foia", "city council", "legislation", "legislative", "election", "procurement",
    "tax", "taxes", "resident", "residents", "citizen", "citizens", "agency", "public health",
]
# Words that suggest it is an AI agent / assistant.
AGENT_TERMS = [
    "agent", "agents", "chatbot", "chat bot", "assistant", "llm", "gpt", "ai", "rag",
    "copilot", "claude", "openai", "language model", "generative",
    "mcp", "model context protocol",  # added after the first labeled run missed an MCP server
]


def _compile(terms):
    return [(t, re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", re.I)) for t in terms]


_PUBLIC = _compile(PUBLIC_TERMS)
_AGENT = _compile(AGENT_TERMS)


@dataclass
class Candidate:
    source: str
    query: str
    name: str
    description: str
    source_url: str
    license: str = ""
    extra: str = ""                       # topics, keywords, homepage...
    public_signals: list[str] = field(default_factory=list)
    agent_signals: list[str] = field(default_factory=list)
    passed_filter: bool = False
    link_status: str = "not checked"
    outcome: str = ""                     # added / duplicate_in_run / already_in_library / rejected / error


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _ssl_context():
    ctx = ssl.create_default_context()
    bundle = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if bundle and Path(bundle).exists():
        ctx.load_verify_locations(bundle)
    return ctx


def http_get(url: str, *, headers: dict | None = None, timeout: int = 20) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            return resp.status, resp.read(2_000_000)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(200_000) if exc.fp else b""


def normalize_url(url: str) -> str:
    """Make URLs comparable: https, lowercase host, no www, no .git, no trailing slash."""
    url = (url or "").strip()
    url = re.sub(r"^git\+", "", url)
    url = re.sub(r"^git@github\.com:", "https://github.com/", url)
    url = re.sub(r"^(ssh|git)://(git@)?", "https://", url)
    parts = urllib.parse.urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return ""
    host = parts.netloc.lower().removeprefix("www.").split("@")[-1]
    path = re.sub(r"\.git$", "", parts.path).rstrip("/")
    # Keep the #fragment: inventory records share one page and differ only by it.
    return urllib.parse.urlunsplit(("https", host, path, "", parts.fragment))


def score(c: Candidate) -> None:
    text = f"{c.name} {c.description} {c.extra}"
    c.public_signals = [t for t, rx in _PUBLIC if rx.search(text)]
    c.agent_signals = [t for t, rx in _AGENT if rx.search(text)]
    c.passed_filter = bool(c.public_signals) and bool(c.agent_signals)


# --------------------------------------------------------------------------- #
# Sources
# --------------------------------------------------------------------------- #

def from_github(query: str, per_query: int) -> list[Candidate]:
    q = urllib.parse.quote(f"{query} in:name,description,topics,readme")
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("CIVIC_GITHUB_TOKEN")  # optional; raises the rate limit
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status, body = http_get(
        f"https://api.github.com/search/repositories?q={q}&per_page={per_query}&sort=stars",
        headers=headers,
    )
    if status != 200:
        msg = json.loads(body or b"{}").get("message", "") if body else ""
        raise RuntimeError(f"GitHub search returned HTTP {status}. {msg[:160]}")
    out = []
    for item in json.loads(body)["items"]:
        out.append(Candidate(
            source="github", query=query,
            name=item["full_name"],
            description=item.get("description") or "",
            source_url=item["html_url"],
            license=((item.get("license") or {}).get("spdx_id") or "").replace("NOASSERTION", ""),
            extra=" ".join(item.get("topics") or []) + " " + (item.get("homepage") or ""),
        ))
    time.sleep(6.5)  # unauthenticated search allows 10 requests per minute
    return out


def from_npm(query: str, per_query: int) -> list[Candidate]:
    q = urllib.parse.quote(query)
    status, body = http_get(f"https://registry.npmjs.org/-/v1/search?text={q}&size={per_query}")
    if status != 200:
        raise RuntimeError(f"npm search returned HTTP {status}")
    out = []
    for obj in json.loads(body)["objects"]:
        pkg = obj["package"]
        links = pkg.get("links") or {}
        url = normalize_url(links.get("repository") or "") or f"https://www.npmjs.com/package/{pkg['name']}"
        lic = ""
        st, doc = http_get(f"https://registry.npmjs.org/{urllib.parse.quote(pkg['name'], safe='@')}/latest")
        if st == 200:
            raw = json.loads(doc).get("license") or ""
            lic = raw if isinstance(raw, str) else raw.get("type", "")
        out.append(Candidate(
            source="npm", query=query, name=pkg["name"],
            description=pkg.get("description") or "", source_url=url, license=lic,
            extra=" ".join(pkg.get("keywords") or []),
        ))
    return out


class _MetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title, self.description, self._in_title = "", "", False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and (a.get("name") or a.get("property") or "").lower() in (
            "description", "og:description"
        ) and not self.description:
            self.description = (a.get("content") or "").strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def from_url(url: str) -> Candidate:
    c = Candidate(source="urls", query="(your list)", name=url, description="", source_url=url)
    try:
        status, body = http_get(url)
        c.link_status = str(status)
        if status == 200:
            p = _MetaParser()
            p.feed(body.decode("utf-8", "replace"))
            c.name = " ".join(p.title.split())[:200] or url
            c.description = p.description[:1000]
    except Exception as exc:  # network errors, timeouts
        c.link_status = f"error: {type(exc).__name__}"
    return c


def check_link(url: str) -> str:
    try:
        status, _ = http_get(url, timeout=15)
        return str(status)
    except Exception as exc:
        return f"error: {type(exc).__name__}"


# --------------------------------------------------------------------------- #
# Run
# --------------------------------------------------------------------------- #

def collect(sources, queries, per_query, urls_file=None, check_links=False):
    candidates, errors = [], []
    for source in sources:
        if source == "urls":
            if not urls_file:
                errors.append("urls: no --urls-file given")
                continue
            lines = Path(urls_file).read_text().splitlines()
            for line in lines:
                if line.strip() and not line.startswith("#"):
                    candidates.append(from_url(line.strip()))
            continue
        fetch = {"github": from_github, "npm": from_npm}[source]
        for q in queries:
            try:
                candidates.extend(fetch(q, per_query))
            except Exception as exc:
                errors.append(f"{source} / '{q}': {exc}")
                if source == "github" and "403" in str(exc):
                    break  # blocked or rate-limited: stop trying this source
    for c in candidates:
        score(c)
        if check_links and c.link_status == "not checked":
            c.link_status = check_link(c.source_url)
    return candidates, errors


def save(conn, candidates, dry_run: bool) -> None:
    seen: set[str] = set()
    existing = {normalize_url(r["source_url"]) for r in conn.execute("SELECT source_url FROM agents")}
    today = datetime.now(timezone.utc).date().isoformat()
    for c in candidates:
        key = normalize_url(c.source_url)
        if key in seen:
            c.outcome = "duplicate_in_run"
            continue
        seen.add(key)
        if key in existing:
            c.outcome = "already_in_library"
        elif not c.passed_filter:
            c.outcome = "rejected"
        elif dry_run:
            c.outcome = "would_add"
        else:
            try:
                record = db.create_agent(
                    conn,
                    {"name": c.name, "description": c.description, "source_url": key,
                     "license": c.license},
                    origin="collector", status="discovered", submitted_by=f"collector:{c.source}",
                )
                note = (f"Auto-collected {today} from {c.source} (query: '{c.query}'). "
                        f"Public-sector signals: {', '.join(c.public_signals)}. "
                        f"AI signals: {', '.join(c.agent_signals)}. Link check: {c.link_status}. "
                        "NOT verified: check that this is really a public-sector AI agent.")
                conn.execute("UPDATE agents SET reviewer_notes = ? WHERE id = ?", (note, record["id"]))
                conn.commit()
                c.outcome = "added"
            except db.ValidationError as exc:
                c.outcome = f"error: {exc}"


def _pct(n, d):
    return f"{(100 * n / d):.0f}%" if d else "n/a"


def write_reports(candidates, errors, args, stamp) -> tuple[Path, Path]:
    REPORT_DIR.mkdir(exist_ok=True)
    csv_path = REPORT_DIR / f"collector_labels_{stamp}.csv"
    md_path = REPORT_DIR / f"collector_report_{stamp}.md"

    with csv_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "query", "name", "source_url", "description", "license",
                    "public_signals", "agent_signals", "passed_filter", "link_status", "outcome",
                    "human_label (yes/no/unsure)", "human_note"])
        for c in candidates:
            if c.outcome == "duplicate_in_run":
                continue
            w.writerow([c.source, c.query, c.name, normalize_url(c.source_url) or c.source_url,
                        c.description[:300], c.license, "; ".join(c.public_signals),
                        "; ".join(c.agent_signals), "yes" if c.passed_filter else "no",
                        c.link_status, c.outcome, "", ""])

    unique = [c for c in candidates if c.outcome != "duplicate_in_run"]
    passed = [c for c in unique if c.passed_filter]
    lines = [
        f"# Collector report ({stamp})",
        "",
        f"- Sources: {', '.join(args.source)}",
        f"- Queries: {', '.join(repr(q) for q in args.queries)}" if set(args.source) - {"urls"} else "",
        f"- Mode: {'dry run (nothing saved)' if args.dry_run else 'saved to database as discovered'}",
        "",
        "## Numbers",
        "",
        "| Measure | Count | Share |",
        "|---|---|---|",
        f"| Results returned by sources | {len(candidates)} | |",
        f"| Duplicates within this run | {len(candidates) - len(unique)} | {_pct(len(candidates) - len(unique), len(candidates))} |",
        f"| Unique candidates | {len(unique)} | |",
        f"| Already in the library | {sum(c.outcome == 'already_in_library' for c in unique)} | |",
        f"| Passed the keyword filter | {len(passed)} | {_pct(len(passed), len(unique))} |",
        f"| Rejected by the filter | {len(unique) - len(passed)} | {_pct(len(unique) - len(passed), len(unique))} |",
        f"| Added to review queue | {sum(c.outcome == 'added' for c in unique)} | |",
        f"| License known (unique candidates) | {sum(bool(c.license) for c in unique)} | {_pct(sum(bool(c.license) for c in unique), len(unique))} |",
        f"| Has a description | {sum(bool(c.description) for c in unique)} | {_pct(sum(bool(c.description) for c in unique), len(unique))} |",
    ]
    checked = [c for c in unique if c.link_status != "not checked"]
    if checked:
        ok = sum(c.link_status == "200" for c in checked)
        lines.append(f"| Links working (of {len(checked)} checked) | {ok} | {_pct(ok, len(checked))} |")
    else:
        lines.append("| Links checked | 0 | run with --check-links |")
    lines += ["", "Missing for every candidate: risks, human oversight and evidence. "
              "Only a human reviewer can fill those in.", ""]
    if errors:
        lines += ["## Problems during the run", ""] + [f"- {e}" for e in errors] + [""]
    lines += ["## Candidates that passed the filter", "",
              "| Name | Source | Public-sector signals | AI signals | License |", "|---|---|---|---|---|"]
    for c in passed:
        lines.append(f"| [{c.name}]({c.source_url}) | {c.source} | {', '.join(c.public_signals)} | "
                     f"{', '.join(c.agent_signals)} | {c.license or '—'} |")
    lines += ["", "## Next step: measure reliability", "",
              f"Open `{csv_path.name}`, fill in `human_label` with yes / no / unsure for each row "
              "(is this really an AI agent used by or built for the public sector?), then run:", "",
              f"    python -m civic_library.evaluate reports/{csv_path.name}", ""]
    md_path.write_text("\n".join(l for l in lines if l is not None))
    return md_path, csv_path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", action="append", choices=["github", "npm", "urls"],
                    help="Where to look. Repeat for several. Default: github")
    ap.add_argument("--query", dest="queries", action="append", help="Search phrase. Repeatable.")
    ap.add_argument("--per-query", type=int, default=15, help="Results per query (max 50)")
    ap.add_argument("--urls-file", help="Text file with one URL per line (for --source urls)")
    ap.add_argument("--check-links", action="store_true", help="Visit each link to see if it works")
    ap.add_argument("--dry-run", action="store_true", help="Make the report but save nothing")
    args = ap.parse_args(argv)
    args.source = args.source or ["github"]
    args.queries = args.queries or DEFAULT_QUERIES
    args.per_query = max(1, min(args.per_query, 50))

    candidates, errors = collect(args.source, args.queries, args.per_query, args.urls_file, args.check_links)
    conn = db.connect()
    save(conn, candidates, args.dry_run)
    conn.close()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    md, csv_path = write_reports(candidates, errors, args, stamp)

    added = sum(c.outcome == "added" for c in candidates)
    print(f"Found {len(candidates)} results; {sum(c.passed_filter for c in candidates)} passed the filter; "
          f"{added} added to the review queue as 'discovered'.")
    for e in errors:
        print("Problem:", e)
    print(f"Report: {md}\nLabels: {csv_path}")


if __name__ == "__main__":
    main()
