"""Auto-apply: sending a job's application, reviewing and tracking it, the field bank and the apply settings."""
from __future__ import annotations

import datetime as dt
import re

from flask import Response, jsonify

from backend import store
from backend.api import ApiError, body, bp, found
from backend.api.jobs import get_job, job_resume
from backend.api.versions import _save
from backend.apply import bank, sites, worker
from backend.apply.answers import CHOICES
from backend.apply.model import ACTIVE, MODES, SENT, settings

IN_PROGRESS = "This job already has an application in progress."
ALREADY_SENT = "This job's application was already sent."
SAVES = ("", "bank", "job")


def _profile() -> dict:
    return store.data().profile or {}


def _app(app_id: int) -> dict:
    return found(store.get_application(app_id), "That application")


def _conflict(app_id: int | None, sent: bool) -> ApiError:
    return ApiError(409, ALREADY_SENT if sent else IN_PROGRESS, application_id=app_id)


def _wrong_state(app: dict, allowed: tuple[str, ...], message: str) -> None:
    if app["status"] not in allowed:
        raise ApiError(409, message)


def _back_in_queue(app: dict, **fields) -> dict:
    """Put the application back for the worker: approved when every answer was approved (and it is a real send),
    else queued. Refuses when the job has another one in progress, or (for a real send) one that was sent."""
    others = [a for a in store.list_applications() if a["job_id"] == app["job_id"] and a["id"] != app["id"]]
    if active := next((a for a in others if a["status"] in ACTIVE), None):
        raise _conflict(active["id"], sent=False)
    if not app["dry_run"] and (sent := next((a for a in others if a["status"] in SENT), None)):
        raise _conflict(sent["id"], sent=True)
    approved = not app["dry_run"] and app["answers"] and all(a.get("known") for a in app["answers"])
    try:
        store.update_application(app["id"], status="approved" if approved else "queued", error="", needs="",
                                 waiting_for="", **fields)
    except store.ApplicationActive as e:
        raise _conflict(e.app_id, sent=False) from None
    worker.kick()
    return _app(app["id"])


# ---------------------------------------------------------------- sending
@bp.post("/jobs/<int:job_id>/apply")
def send_application(job_id: int):
    """Save the resume shown now as a version and queue its application."""
    job = get_job(job_id)
    data = body()
    short = data.get("short") or []
    if not isinstance(short, list):
        raise ApiError(400, "'short' must be a list of slots.")
    mode = data.get("mode") or settings()["mode"]
    if mode not in MODES:
        raise ApiError(400, "mode must be auto or review.")
    version = _save(job, job_resume(job, short))
    try:
        app = store.create_application(job_id, version["id"], mode=mode, dry_run=bool(data.get("dry_run")))
    except store.ApplicationActive as e:  # the version stays, as after a download
        raise _conflict(e.app_id, e.sent) from None
    worker.kick()
    return jsonify(app), 201


@bp.get("/applications")
def list_applications():
    apps = store.list_applications()
    if any(a["status"] in ("queued", "approved") for a in apps):
        worker.kick()
    return jsonify({"applications": apps,
                    "needs_you": sum(a["status"] in ("review", "needs_you", "unsure") for a in apps)})


@bp.get("/applications/<int:app_id>")
def get_application(app_id: int):
    return jsonify({**_app(app_id), "events": store.list_events(app_id)})


@bp.get("/applications/<int:app_id>/events/<int:event_id>/shot")
def event_shot(app_id: int, event_id: int):
    return Response(found(store.event_shot(app_id, event_id), "That screenshot"), mimetype="image/png")


# ---------------------------------------------------------------- review
def _edited(app: dict, edits) -> list[dict]:
    """The application's answers with your edits, every one approved (known)."""
    if not isinstance(edits, list) or not all(isinstance(e, dict) for e in edits):
        raise ApiError(400, "answers must be a list of {qid, value, save}.")
    by_qid = {e.get("qid"): e for e in edits}
    questions = {q["id"]: q for q in app["questions"]}
    out = []
    for answer in app["answers"]:
        edit = by_qid.get(answer["qid"], {})
        value = edit.get("value", answer["value"])
        save = edit.get("save", answer.get("save", ""))
        if isinstance(value, str):
            value = value.strip()
        elif not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            raise ApiError(400, "An answer is text, or a list of options.")
        if save not in SAVES:
            raise ApiError(400, "save must be bank or job.")
        q = questions.get(answer["qid"], {})
        if q.get("kind") in CHOICES and q.get("options"):
            for v in value if isinstance(value, list) else [value] if value else []:
                if v not in q["options"]:
                    raise ApiError(400, f"“{v}” is not one of the options for “{q['label']}”.")
        if q.get("required") and value in ("", []):
            raise ApiError(400, "Answer every required question first.")
        out.append({**answer, "value": value, "save": save, "known": True})
    return out


@bp.post("/applications/<int:app_id>/approve")
def approve(app_id: int):
    """Approve the answers (with your edits); those marked Save to bank teach the bank. The worker then sends it."""
    app = _app(app_id)
    _wrong_state(app, ("review",), "Only an application waiting for review can be approved.")
    answers = _edited(app, body().get("answers") or [])
    questions = {q["id"]: q for q in app["questions"]}
    learned = [a for a in answers if a["save"] == "bank" and a["qid"] in questions]
    if learned:
        fields = bank.load()
        for a in learned:
            fields = bank.learn(fields, questions[a["qid"]], a)
        try:
            bank.save(fields)
        except ValueError as e:
            raise ApiError(400, str(e)) from None
    store.update_application(app_id, status="approved", answers=answers, needs="")
    worker.kick()
    return jsonify(_app(app_id))


@bp.post("/applications/<int:app_id>/cancel")
def cancel(app_id: int):
    app = _app(app_id)
    if app["status"] == "submitting":
        raise ApiError(409, "It is being sent right now.")
    _wrong_state(app, ACTIVE, "Only an application in progress can be cancelled.")
    store.update_application(app_id, status="cancelled", waiting_for="", needs="")
    store.add_event(app_id, "cancelled", "Cancelled.")
    worker.send(app_id, "cancel")
    return jsonify(_app(app_id))


@bp.post("/applications/<int:app_id>/retry")
def retry(app_id: int):
    app = _app(app_id)
    _wrong_state(app, ("failed", "cancelled", "needs_you"), "Only a failed, cancelled or waiting application can be "
                                                            "tried again.")
    return jsonify(_back_in_queue(app))


@bp.post("/applications/<int:app_id>/here")
def here(app_id: int):
    """I'm here: run it now, first in the queue, with the browser shown and waiting for you at any challenge."""
    app = _app(app_id)
    _wrong_state(app, ("needs_you", "failed"), "Only an application that needs you can be run now.")
    return jsonify(_back_in_queue(app, attended=True))


@bp.post("/applications/<int:app_id>/input")
def enter_code(app_id: int):
    app = _app(app_id)
    if app["waiting_for"] != "code":
        raise ApiError(409, "This application isn't waiting for a code.")
    code = str(body().get("code") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{4,10}", code):
        raise ApiError(400, "The code is 4 to 10 letters or digits.")
    worker.send(app_id, "code", code)
    return jsonify(app)


@bp.post("/applications/<int:app_id>/mark-sent")
def mark_sent(app_id: int):
    """You checked: it was sent. The job is marked sent with this version."""
    app = _app(app_id)
    _wrong_state(app, ("unsure",), "Only an application whose sending is unsure can be marked as sent.")
    now = dt.datetime.now(dt.UTC)
    store.update_application(app_id, status="submitted", submitted_at=now, needs="", error="")
    store.update_job(app["job_id"], sent_version_id=app["version_id"], sent_at=now)
    if app["recipe"]:
        sites.trust(app["recipe"])
    store.add_event(app_id, "submitted", "Marked as sent.")
    return jsonify(_app(app_id))


@bp.post("/applications/<int:app_id>/submit-again")
def submit_again(app_id: int):
    """You checked: it wasn't sent. Fill and submit again, with you watching."""
    app = _app(app_id)
    _wrong_state(app, ("unsure",), "Only an application whose sending is unsure can be submitted again.")
    store.update_application(app_id, status="approved", attended=True, needs="", error="")
    worker.kick()
    return jsonify(_app(app_id))


# ---------------------------------------------------------------- settings
@bp.get("/apply/settings")
def get_apply_settings():
    return jsonify(settings())


@bp.put("/apply/settings")
def put_apply_settings():
    data, current = body(), settings()
    if "mode" in data:
        if data["mode"] not in MODES:
            raise ApiError(400, "mode must be auto or review.")
        current["mode"] = data["mode"]
    if "show_browser" in data:
        if not isinstance(data["show_browser"], bool):
            raise ApiError(400, "show_browser must be true or false.")
        current["show_browser"] = data["show_browser"]
    store.put_doc("apply_settings", current)
    return jsonify(current)


# ---------------------------------------------------------------- the field bank
@bp.get("/field-bank")
def get_field_bank():
    return jsonify({"fields": bank.views(bank.load(), _profile())})


@bp.put("/field-bank")
def put_field_bank():
    try:
        fields = bank.save(body().get("fields"))
    except ValueError as e:
        raise ApiError(400, str(e)) from None
    return jsonify({"fields": bank.views(fields, _profile())})
