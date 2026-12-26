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


def test_web_submit_enters_queue(client, conn):
    resp = client.post("/submit", data={"name": "Form Agent", "source_url": "https://a.example/form"})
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
