"""Tests for the review rules. Run:  python -m pytest -q"""

import pytest

from civic_library import db
from civic_library.seed import seed


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("CIVIC_DB_PATH", str(tmp_path / "test.db"))
    c = db.connect()
    seed(c)
    yield c
    c.close()


@pytest.fixture()
def client(conn):
    import app as web
    web.app.config["TESTING"] = True
    return web.app.test_client()


def test_seed_has_five_labeled_examples(conn):
    rows = conn.execute("SELECT * FROM agents").fetchall()
    assert len(rows) == 5
    assert all(r["is_example"] == 1 and r["name"].startswith("[EXAMPLE]") for r in rows)
    assert all("example.org" in r["source_url"] for r in rows)


def test_seed_is_idempotent(conn):
    assert seed(conn) == 0


def test_records_have_required_fields(conn):
    record = db.get_agent(conn, 1)
    for field in ("source_url", "license", "last_reviewed", "risks", "human_oversight", "evidence"):
        assert field in record


@pytest.mark.parametrize("origin", ["web_form", "mcp", "collector"])
def test_new_records_cannot_start_verified(conn, origin):
    with pytest.raises(db.ValidationError):
        db.create_agent(conn, {"name": "X", "source_url": "https://a.example/x"}, origin=origin, status="verified")


def test_submission_goes_to_queue_not_search(conn):
    rec = db.create_agent(conn, {"name": "Queue Test", "source_url": "https://a.example/q"}, origin="web_form")
    assert rec["status"] == "submitted" and rec["published"] is False
    assert db.search_agents(conn, "Queue Test") == []
    assert all(r["id"] != rec["id"] for r in db.list_verified_agents(conn))


def test_duplicate_source_url_rejected(conn):
    with pytest.raises(db.ValidationError, match="already in the library"):
        db.create_agent(conn, {"name": "Dup", "source_url": "https://example.org/civic-agents/permit-helper/"}, origin="mcp")


def test_bad_url_rejected(conn):
    with pytest.raises(db.ValidationError):
        db.create_agent(conn, {"name": "Bad", "source_url": "javascript:alert(1)"}, origin="web_form")


def test_verify_requires_complete_fields_and_reviewer(conn):
    rec = db.create_agent(conn, {"name": "Incomplete", "source_url": "https://a.example/i"}, origin="web_form")
    with pytest.raises(db.ValidationError, match="Reviewer name"):
        db.set_status(conn, rec["id"], "needs_review", reviewer="")
    with pytest.raises(db.ValidationError, match="Fill in these fields"):
        db.set_status(conn, rec["id"], "verified", reviewer="Ana")
    db.update_fields(conn, rec["id"], {"license": "MIT", "risks": "r", "human_oversight": "h", "evidence": "e"}, reviewer="Ana")
    done = db.set_status(conn, rec["id"], "verified", reviewer="Ana", note="checked source")
    assert done["published"] and done["last_reviewed"] and done["reviewed_by"] == "Ana"
    assert [h["new_status"] for h in db.get_history(conn, rec["id"])][-1] == "verified"
    assert db.search_agents(conn, "Incomplete")[0]["id"] == rec["id"]


def test_archived_records_leave_search(conn):
    db.set_status(conn, 1, "archived", reviewer="Ana")
    assert all(r["id"] != 1 for r in db.list_verified_agents(conn))


def test_web_search_shows_only_verified(client):
    html = client.get("/").get_data(as_text=True)
    assert "Permit Helper" in html
    assert "Benefits Eligibility" not in html  # needs_review
    assert "Meeting Minutes" not in html       # discovered


def test_web_unverified_detail_is_404(client):
    assert client.get("/agents/1").status_code == 200
    assert client.get("/agents/4").status_code == 404


def _token(client, path="/submit"):
    import re
    return re.search(r'name="csrf" value="([^"]+)"', client.get(path).get_data(as_text=True)).group(1)


def test_web_submit_enters_queue(client, conn):
    resp = client.post("/submit", data={"name": "Form Agent", "source_url": "https://a.example/form",
                                        "csrf": _token(client)})
    assert resp.status_code == 200 and "review queue" in resp.get_data(as_text=True)
    rec = conn.execute("SELECT * FROM agents WHERE name = 'Form Agent'").fetchone()
    assert rec["status"] == "submitted" and rec["origin"] == "web_form"
    assert "Form Agent" not in client.get("/?q=Form").get_data(as_text=True)
    assert "Form Agent" in client.get("/review").get_data(as_text=True)


def test_mcp_tools_cannot_publish(conn):
    import mcp_server
    out = mcp_server.submit_agent(name="MCP Agent", source_url="https://a.example/mcp")
    assert out["accepted"] and out["published"] is False
    assert mcp_server.search_agents(query="MCP Agent")["count"] == 0
    assert "warning" in mcp_server.get_agent(out["id"])
    assert mcp_server.get_agent(99999)["found"] is False
    names = {"search_agents", "get_agent", "submit_agent", "list_verified_agents"}
    assert {n for n in dir(mcp_server) if "verify" in n or "publish" in n or "set_status" in n} == set()
    assert names <= set(dir(mcp_server))


# --------------------------------------------------------------------------- #
# Collector (no network: candidates are built by hand)
# --------------------------------------------------------------------------- #

from civic_library import collector as col


def _cand(name, desc, url, source="npm"):
    c = col.Candidate(source=source, query="q", name=name, description=desc, source_url=url, license="MIT")
    col.score(c)
    return c


def test_normalize_url_makes_duplicates_match():
    a = col.normalize_url("git+https://github.com/BetaNYC/nyc-311-mcp.git")
    b = col.normalize_url("https://www.github.com/BetaNYC/nyc-311-mcp/")
    assert a == b == "https://github.com/BetaNYC/nyc-311-mcp"


def test_filter_needs_public_and_ai_signals():
    assert _cand("x", "MCP server for NYC 311 reporting", "https://a.example/1").passed_filter
    assert not _cand("x", "React chatbot component", "https://a.example/2").passed_filter  # AI only
    assert not _cand("x", "City timezone lookup", "https://a.example/3").passed_filter     # public only
    assert not _cand("x", "Email parser", "https://a.example/4").passed_filter  # 'ai' inside 'email'


def test_collector_only_adds_discovered_and_skips_duplicates(conn):
    cands = [
        _cand("Gov Bot", "Government benefits chatbot", "https://a.example/gov-bot"),
        _cand("Gov Bot copy", "Government benefits chatbot", "https://a.example/gov-bot/"),
        _cand("Chat UI", "React chatbot", "https://a.example/chat"),
        _cand("Seed", "City permit AI assistant", "https://example.org/civic-agents/permit-helper"),
    ]
    col.save(conn, cands, dry_run=False)
    assert [c.outcome for c in cands] == ["added", "duplicate_in_run", "rejected", "already_in_library"]
    rec = conn.execute("SELECT * FROM agents WHERE name = 'Gov Bot'").fetchone()
    assert rec["status"] == "discovered" and rec["origin"] == "collector"
    assert rec["evidence"] == ""  # reviewers must supply evidence themselves
    assert "NOT verified" in rec["reviewer_notes"]
    assert db.search_agents(conn, "Gov Bot") == []  # not public


def test_collector_dry_run_saves_nothing(conn):
    before = conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
    col.save(conn, [_cand("Gov Bot", "Government AI agent", "https://a.example/dry")], dry_run=True)
    assert conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == before


def test_evaluate_counts(tmp_path):
    from civic_library.evaluate import evaluate
    p = tmp_path / "labels.csv"
    p.write_text(
        "source,name,passed_filter,human_label (yes/no/unsure)\n"
        "npm,a,yes,yes\nnpm,b,yes,no\nnpm,c,no,yes\nnpm,d,no,no\nnpm,e,no,unsure\n"
    )
    out = evaluate(str(p))
    assert "precision 50%" in out and "(recall): 50%" in out and "plus 1 unsure" in out


# --------------------------------------------------------------------------- #
# Official inventory importer (small made-up file in the federal format)
# --------------------------------------------------------------------------- #

from civic_library import importer as imp

FED_HEADER = ("agency,agency_name,id,use_case_name,agency_bureau,is_withheld,development_stage,"
              "is_high_impact,topic_area,classification,problem_solved,benefits,system_outputs,code_url,"
              "hi_potential_impacts,hi_failsafe_presence,hi_testing_conducted\n")


def _fed_csv(tmp_path, rows):
    p = tmp_path / "fed.csv"
    p.write_text(FED_HEADER + "".join(rows), encoding="utf-8-sig")
    return p


def test_federal_import_filters_agents_and_saves_discovered(tmp_path, conn):
    p = _fed_csv(tmp_path, [
        'X,Agency X,X-1,Benefits Chatbot,,No,Deployed,High-impact,Benefits,Generative AI,'
        'Answers resident questions,Faster help,Chat responses,,Wrong answers,Staff can override,Tested on 500 questions\n',
        'X,Agency X,X-2,Plate Reader,,No,Deployed,Not High-impact,Law,Computer Vision,'
        'Helps officers and agents find vehicles,,,,,,\n',
        'X,Agency X,X-3,Secret Tool,,Yes - Prohibited by Law,Deployed,,,,chatbot,,,,,,\n',
        'X,Agency X,X-4,Old Bot,,No,Retired,,,,A retired chatbot,,,,,,\n',
        'X,Agency X,X-5,Staff Copilot,,No,Pilot,,,,An AI assistant for staff,,,,,,\n',
        'X,Agency X,X-6,Lit Review,,No,Pilot,,,,Screens abstracts with large language models,,,,,,\n',
    ])
    items = imp.read_us_federal_2025(p)
    assert [i.source_id for i in items] == ["X-1", "X-2", "X-4", "X-5", "X-6"]  # withheld row dropped
    assert [i.is_agent_guess for i in items] == [True, False, True, True, False]  # "agents" = officers
    assert [i.weak for i in items] == [False, False, False, False, True]  # only "uses an LLM"
    imp.save(conn, items, only_agents=True, stages={"Deployed", "Pilot"}, limit=None,
             dry_run=False, source_name="test inventory")
    # two records that share the inventory page must both be added (they differ by #id)
    assert [i.outcome for i in items] == ["added", "not_agent", "skipped_stage", "added", "not_agent"]
    rec = conn.execute("SELECT * FROM agents WHERE name = 'Benefits Chatbot'").fetchone()
    assert rec["status"] == "discovered" and rec["deployment_stage"] == "Deployed"
    assert rec["human_oversight"].startswith("Agency-reported")
    assert "Tested on 500" in rec["evidence"] and "Faster help" not in rec["evidence"]
    assert db.search_agents(conn, "Benefits Chatbot") == []
    # importing again adds nothing
    again = imp.read_us_federal_2025(p)
    imp.save(conn, again, only_agents=True, stages={"Deployed"}, limit=None, dry_run=False, source_name="t")
    assert again[0].outcome == "already_in_library"
    imp.save(conn, again, only_agents=True, stages={"Pilot"}, limit=None, dry_run=False, source_name="t",
             include_weak=True)
    assert again[4].outcome == "added"  # weak matches only with include_weak


def test_old_database_gets_new_column(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(db.SCHEMA.replace("    deployment_stage TEXT   NOT NULL DEFAULT '',  -- e.g. Pilot, Deployed, Retired\n", ""))
    old.close()
    conn = db.connect(path)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(agents)")}
    assert "deployment_stage" in cols
    db.create_agent(conn, {"name": "A", "source_url": "https://a.example/old", "deployment_stage": "Pilot"},
                    origin="web_form")


def test_forms_without_csrf_token_are_refused(client, conn):
    resp = client.post("/submit", data={"name": "Forged", "source_url": "https://a.example/forged"})
    assert resp.status_code == 400
    assert conn.execute("SELECT COUNT(*) FROM agents WHERE name = 'Forged'").fetchone()[0] == 0


def test_review_password(client, monkeypatch):
    import app as web
    monkeypatch.setattr(web, "REVIEW_PASSWORD", "s3cret")
    assert client.get("/review").status_code == 302  # sent to sign-in
    assert client.get("/").status_code == 200  # public pages stay open
    token = _token(client, "/login")
    assert "Wrong password" in client.post("/login", data={"password": "no", "csrf": token},
                                           follow_redirects=True).get_data(as_text=True)
    client.post("/login", data={"password": "s3cret", "csrf": token})
    assert client.get("/review").status_code == 200


def test_queue_filters_by_origin(client, conn):
    db.create_agent(conn, {"name": "From MCP", "source_url": "https://a.example/m"}, origin="mcp")
    html = client.get("/review?status=all&origin=mcp").get_data(as_text=True)
    assert "From MCP" in html and "Permit Helper" not in html


def test_nyc_import_keeps_newest_report_per_tool(tmp_path, conn):
    p = tmp_path / "nyc.csv"
    p.write_text(
        "year,agency,department,tool_name,tool_desc,purpose_desc,data_output,autonomy,frequency,"
        "population_type,identifying_info,data_input,vendor_name,vendor_type,website,purpose_type,"
        "computation_type,analysis_type\n"
        "2024,Office X,,City Chatbot,Old text,,,Supervised,Daily,Individuals,NA,NA,NA,NA,NA,"
        "Information presentation,NA,NA\n"
        "2025,Office X,,City Chatbot,An AI chatbot that answers resident questions,,Answers,"
        "Supervised,Daily,Individuals,NA,NA,Vendor Y,Off-the-shelf,https://x.example,"
        "Information presentation,NA,NA\n"
        "2025,Office X,,Caseload Model,Forecasts caseloads,,,Informative,Weekly,NA,NA,NA,NA,NA,NA,"
        "Resource allocation,Forecasting,NA\n"
        "2025,Office X,,Phone Pilot,An LLM-powered voice call solution for residents,,,NA,NA,NA,"
        "NA,NA,NA,NA,NA,NA,NA,NA\n",
        encoding="utf-8",
    )
    items = imp.read_nyc_ll35(p)
    assert len(items) == 3
    bot = next(i for i in items if i.data["name"] == "City Chatbot")
    assert "answers resident questions" in bot.data["description"]  # 2025 text, not 2024
    assert bot.data["deployment_stage"] == "In use (reported 2025)"
    assert bot.data["human_oversight"].startswith("Agency-reported (NYC Algorithmic Tools Report 2025)")
    assert [i.is_agent_guess for i in items] == [True, False, True]  # voice call solution counts
    imp.save(conn, items, only_agents=True, stages=None, limit=None, dry_run=False, source_name="NYC test")
    rec = conn.execute("SELECT * FROM agents WHERE name = 'City Chatbot'").fetchone()
    assert rec["status"] == "discovered" and rec["jurisdiction"] == "New York City, NY"
    assert "Agency website: https://x.example" in rec["reviewer_notes"]
