"""Civic Agent Library web app.

Run:  python app.py      then open http://127.0.0.1:8000

Pages
  /                 Public search (verified records only)
  /agents/<id>      Public detail page (verified records only)
  /submit           Form to suggest an agent or source URL (goes to review queue)
  /review           Review queue (all statuses) - prototype has no login
  /review/<id>      Review one record: edit fields, change status, see history
"""

from __future__ import annotations

import os

from flask import Flask, abort, flash, g, redirect, render_template, request, url_for

from civic_library import db
from civic_library.seed import seed

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-only-not-secret")

STATUS_LABELS = {
    "discovered": "Discovered",
    "submitted": "Submitted",
    "needs_review": "Needs review",
    "verified": "Verified",
    "archived": "Archived",
}
FIELD_LABELS = {
    "name": "Agent name",
    "description": "What it does",
    "organization": "Organization",
    "jurisdiction": "Jurisdiction",
    "category": "Category",
    "source_url": "Source URL",
    "license": "License",
    "risks": "Risks",
    "human_oversight": "Human oversight",
    "evidence": "Evidence",
}


def get_db():
    if "conn" not in g:
        g.conn = db.connect()
    return g.conn


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("conn", None)
    if conn is not None:
        conn.close()


@app.context_processor
def inject_globals():
    return {"STATUS_LABELS": STATUS_LABELS, "FIELD_LABELS": FIELD_LABELS, "STATUSES": db.STATUSES}


# --------------------------------------------------------------------------- #
# Public pages
# --------------------------------------------------------------------------- #

@app.get("/")
def index():
    conn = get_db()
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    results = db.search_agents(conn, q, category=category)
    return render_template(
        "index.html",
        results=results,
        q=q,
        category=category,
        categories=db.list_categories(conn),
        counts=db.status_counts(conn),
    )


@app.get("/agents/<int:agent_id>")
def agent_detail(agent_id: int):
    record = db.get_agent(get_db(), agent_id)
    if record is None or not record["published"]:
        abort(404)
    return render_template("agent.html", a=record)


@app.route("/submit", methods=["GET", "POST"])
def submit():
    form = {k: "" for k in db.EDITABLE_FIELDS} | {"submitted_by": ""}
    if request.method == "POST":
        form = {k: request.form.get(k, "") for k in form}
        try:
            record = db.create_agent(
                get_db(),
                form,
                origin="web_form",
                status="submitted",
                submitted_by=form["submitted_by"],
            )
        except db.ValidationError as exc:
            flash(str(exc), "error")
        else:
            return render_template("submitted.html", a=record)
    return render_template("submit.html", form=form)


# --------------------------------------------------------------------------- #
# Review pages (human reviewers only)
# --------------------------------------------------------------------------- #

@app.get("/review")
def review_queue():
    conn = get_db()
    status = request.args.get("status", "queue")
    if status == "queue":
        statuses = ("discovered", "submitted", "needs_review")
    elif status in db.STATUSES:
        statuses = (status,)
    else:
        statuses = db.STATUSES
    records = db.search_agents(conn, request.args.get("q", ""), statuses=statuses, limit=200)
    return render_template(
        "review.html", records=records, status=status, counts=db.status_counts(conn),
        q=request.args.get("q", ""),
    )


@app.get("/review/<int:agent_id>")
def review_detail(agent_id: int):
    conn = get_db()
    record = db.get_agent(conn, agent_id)
    if record is None:
        abort(404)
    return render_template("review_detail.html", a=record, history=db.get_history(conn, agent_id))


@app.post("/review/<int:agent_id>/status")
def review_set_status(agent_id: int):
    try:
        record = db.set_status(
            get_db(),
            agent_id,
            request.form.get("new_status", ""),
            reviewer=request.form.get("reviewer", ""),
            note=request.form.get("note", ""),
        )
    except db.ValidationError as exc:
        flash(str(exc), "error")
    else:
        flash(f"Status changed to {STATUS_LABELS[record['status']]}.", "ok")
    return redirect(url_for("review_detail", agent_id=agent_id))


@app.post("/review/<int:agent_id>/edit")
def review_edit(agent_id: int):
    data = {k: request.form.get(k) for k in db.EDITABLE_FIELDS}
    try:
        db.update_fields(get_db(), agent_id, data, reviewer=request.form.get("reviewer", ""))
    except db.ValidationError as exc:
        flash(str(exc), "error")
    else:
        flash("Fields saved. Status was not changed.", "ok")
    return redirect(url_for("review_detail", agent_id=agent_id))


def init_db() -> None:
    conn = db.connect()
    added = seed(conn)
    conn.close()
    if added:
        print(f"Seeded {added} example records into {db.db_path()}")


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", "8000"))
    print(f"Civic Agent Library running at http://127.0.0.1:{port}")
    # 127.0.0.1 = only reachable from this computer. The review page has no login.
    app.run(host="127.0.0.1", port=port, debug=False)
