"""Auto-apply: sending a job's application, reviewing and tracking it, the field bank and the apply settings."""
from __future__ import annotations

import datetime as dt
import re

from flask import Response, jsonify

from backend import resumes, store
from backend.api import ApiError, body, bp, found, text_field
from backend.api.jobs import get_job, job_resume
from backend.apply import bank, recorder, sites, worker
from backend.apply.answers import CHOICES
from backend.apply.model import ACTIVE, AGAIN, BY_HAND, MAX_FIX_TRIES, MODES, SENT, settings, slug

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
    else queued, with the turn of one asked for by hand. Refuses when the job has another one in progress, or (for a
    real send) one that was sent."""
    others = [a for a in store.list_applications() if a["job_id"] == app["job_id"] and a["id"] != app["id"]]
    if active := next((a for a in others if a["status"] in ACTIVE), None):
        raise _conflict(active["id"], sent=False)
    if not app["dry_run"] and (sent := next((a for a in others if a["status"] in SENT), None)):
        raise _conflict(sent["id"], sent=True)
    approved = not app["dry_run"] and app["answers"] and all(a.get("known") for a in app["answers"])
    try:
        store.update_application(app["id"], status="approved" if approved else "queued", error="", needs="",
                                 waiting_for="", turn=BY_HAND, **fields)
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
    version = resumes.save(job, job_resume(job, short))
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
                    "needs_you": sum(a["status"] in ("review", "needs_you", "unsure") for a in apps),
                    "doing": worker.doing()})


@bp.get("/applications/<int:app_id>")
def get_application(app_id: int):
    return jsonify({**_app(app_id), "events": store.list_events(app_id), "diagnosing": worker.is_looking_into(app_id)})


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
    turn = BY_HAND if app["turn"] == AGAIN else app["turn"]  # you dealt with a second try, so it goes first
    store.update_application(app_id, status="approved", answers=answers, needs="", turn=turn)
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
    return jsonify(_back_in_queue(app, attended=False))  # still set after an I'm here you cancelled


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
    if app["recipe"] and not app["fix"]:  # a repaired run says nothing for the recipe on its own
        sites.trust(app["recipe"])
    store.add_event(app_id, "submitted", "Marked as sent.")
    return jsonify(_app(app_id))


@bp.post("/applications/<int:app_id>/mark-failed")
def mark_failed(app_id: int):
    """You checked: it failed, whatever the app made of it. The job is no longer marked as sent, and Claude looks into
    it with what you say went wrong. Nothing is sent again until you press Retry."""
    app = _app(app_id)
    _wrong_state(app, SENT, "Only an application that was sent, or may have been, can be marked as failed.")
    details = text_field(body(), "details")
    if not details:
        raise ApiError(400, "Say what went wrong.")
    message = f"You marked it as failed: {details}"
    store.update_application(app_id, status="failed", error=message, needs="", submitted_at=None, fix=None)
    if app["status"] == "submitted":  # take back what sending it did
        if store.get_job(app["job_id"])["sent_version_id"] == app["version_id"]:
            store.update_job(app["job_id"], sent_version_id=None, sent_at=None)
        if not app["fix"]:
            sites.distrust(app["recipe"])
    store.add_event(app_id, "failed", message)
    worker.look_into(app, details)
    return jsonify(_app(app_id))


@bp.post("/applications/<int:app_id>/submit-again")
def submit_again(app_id: int):
    """You checked: it wasn't sent. Fill and submit again, with you watching."""
    app = _app(app_id)
    _wrong_state(app, ("unsure",), "Only an application whose sending is unsure can be submitted again.")
    # turn BY_HAND: it may have been sent once, so it must get no second try, which nobody would be watching
    store.update_application(app_id, status="approved", attended=True, needs="", error="", turn=BY_HAND)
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
    for name in ("fix_tries", "code_tries"):
        if name in data:
            if type(data[name]) is not int or not 0 <= data[name] <= MAX_FIX_TRIES:
                raise ApiError(400, f"{name} must be a whole number from 0 to {MAX_FIX_TRIES}.")
            current[name] = data[name]
    current["code_tries"] = min(current["code_tries"], current["fix_tries"])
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


# ---------------------------------------------------------------- site macros
def _site_url(data: dict) -> str:
    url = text_field(data, "url")
    if not url.lower().startswith(("http://", "https://")):
        raise ApiError(400, "The address must start with http:// or https://.")
    return url


def _window(start, url: str):
    try:
        return start(url)
    except recorder.RecorderUnavailable as e:
        raise ApiError(409, str(e)) from None


@bp.get("/recipes")
def list_recipes():
    doc = sites.load()
    return jsonify({
        "builtin": [{"key": r.key, "name": r.name, "trusted": sites.is_trusted(r.key, doc)} for r in sites.BUILTIN],
        "recorded": [{**e, "trusted": sites.is_trusted(e["key"], doc)} for e in doc["recorded"]],
    })


@bp.post("/recipes")
def save_recipe():
    """Keep a recorded macro (its steps checked again), in place of one with the same name."""
    data = body()
    name, pattern = text_field(data, "name"), text_field(data, "pattern")
    if not slug(name):
        raise ApiError(400, "Give the macro a name.")
    if not pattern:
        raise ApiError(400, "Say which addresses the macro is for, such as www.example.com/jobs/*.")
    try:
        steps = recorder.clean_steps(data.get("steps"))
    except ValueError as e:
        raise ApiError(400, str(e)) from None
    submit = data.get("submit_step")
    if not isinstance(submit, int) or isinstance(submit, bool) or not 0 <= submit < len(steps) \
            or steps[submit]["action"] not in recorder.SUBMIT_ACTIONS:
        raise ApiError(400, "'submit_step' must point at the click (or key press) that sends the application.")
    entry = {"key": f"recorded:{slug(name)}", "name": name, "pattern": pattern, "steps": steps, "submit_step": submit,
             "created_at": dt.datetime.now(dt.UTC).isoformat()}
    sites.save_recorded(entry)
    return jsonify(entry), 201


@bp.delete("/recipes/<key>")
def delete_recipe(key: str):
    if key == sites.GENERIC.key or any(r.key == key for r in sites.BUILTIN):
        raise ApiError(400, "Built-in recipes can't be deleted.")
    found(True if sites.delete_recorded(key) else None, "That macro")
    return jsonify({"deleted": key})


@bp.post("/recipes/<key>/test")
def try_recipe(key: str):
    """A dry run of a job's application with this recipe: everything but the final click."""
    known = {sites.GENERIC.key, *(r.key for r in sites.BUILTIN), *(e["key"] for e in sites.load()["recorded"])}
    found(key if key in known else None, "That recipe")
    job_id = body().get("job_id")
    if not isinstance(job_id, int) or isinstance(job_id, bool):
        raise ApiError(400, "'job_id' must be a job's number.")
    job = get_job(job_id)
    version = resumes.save(job, job_resume(job))
    try:
        app = store.create_application(job_id, version["id"], mode="review", dry_run=True, recipe=key)
    except store.ApplicationActive as e:
        raise _conflict(e.app_id, e.sent) from None
    worker.kick()
    return jsonify(app), 201


@bp.post("/recipes/record")
def record_macro():
    """Open Playwright's recorder on a page; poll GET /recipes/record/<id> for the steps once you close it."""
    return jsonify({"id": _window(recorder.start_recording, _site_url(body()))}), 202


@bp.get("/recipes/record/<rec_id>")
def get_recording(rec_id: str):
    return jsonify(found(recorder.recording(rec_id), "That recording"))


@bp.post("/recipes/sign-in")
def sign_in():
    """Open the app's browser on a site so you can sign in; the session is kept for applying and recording."""
    url = _site_url(body())
    _window(recorder.start_sign_in, url)
    return jsonify({"opened": url}), 202

