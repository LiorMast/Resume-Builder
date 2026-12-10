"""The auto-apply API: the job's form link, the field bank, sending, review and tracking (needs Postgres)."""
import pytest

from backend import store
from backend.apply import bank, worker
from tests.test_api import _job, client  # noqa: F401  (the app with a profile, parts and keywords)

pytestmark = pytest.mark.usefixtures("db")


def test_job_apply_url_set_and_validated(client):  # noqa: F811
    view = _job(client, apply_url="https://job-boards.greenhouse.io/acme/jobs/1")
    job_id = view["job"]["id"]
    assert view["job"]["apply_url"] == "https://job-boards.greenhouse.io/acme/jobs/1"
    r = client.patch(f"/api/jobs/{job_id}", json={"apply_url": "ftp://x"})
    assert r.status_code == 400 and "http" in r.json["error"]
    r = client.patch(f"/api/jobs/{job_id}", json={"apply_url": " https://jobs.lever.co/a/1/apply "})
    assert r.status_code == 200 and r.json["job"]["apply_url"] == "https://jobs.lever.co/a/1/apply"
    assert client.patch(f"/api/jobs/{job_id}", json={"apply_url": ""}).json["job"]["apply_url"] == ""
    assert client.post("/api/jobs", json={"title": "X", "apply_url": "javascript:alert(1)"}).status_code == 400


def _send(client, **payload):  # noqa: F811
    job_id = _job(client)["job"]["id"]
    r = client.post(f"/api/jobs/{job_id}/apply", json=payload)
    assert r.status_code == 201, r.json
    return job_id, r.json


def _q(qid, label, kind="text", required=True, options=()):
    return {"id": qid, "label": label, "kind": kind, "required": required, "options": list(options), "name": "",
            "accept": "", "locator": f"#{qid}"}


def _a(qid, value="", field="", source="missing", known=False):
    return {"qid": qid, "value": value, "field": field, "source": source, "known": known, "save": ""}


def _in_review(app_id):
    store.update_application(app_id, status="review", questions=[
        _q("first_name", "First name"), _q("notice", "Notice period in days"),
        _q("sponsor", "Do you need sponsorship?", "choice", options=["Yes", "No"]),
        _q("hobby", "Hobbies", required=False)], answers=[
        _a("first_name", "Test", "first_name", "profile", True), _a("notice", field="notice_period", source="guessed"),
        _a("sponsor", "No", "sponsorship", "bank"), _a("hobby", source="blank")])


def test_send_saves_version_and_queues(client):  # noqa: F811
    job_id, app = _send(client, short=[], dry_run=True)
    assert (app["status"], app["mode"], app["dry_run"]) == ("queued", "auto", True)
    assert [v["id"] for v in store.list_versions(job_id=job_id)] == [app["version_id"]]
    store.put_doc("apply_settings", {"mode": "review", "show_browser": False})
    assert _send(client)[1]["mode"] == "review"
    assert _send(client, mode="auto")[1]["mode"] == "auto"
    job_id = _job(client)["job"]["id"]
    assert client.post(f"/api/jobs/{job_id}/apply", json={"mode": "later"}).status_code == 400
    assert client.post(f"/api/jobs/{job_id}/apply", json={"short": "x"}).status_code == 400
    assert client.post("/api/jobs/999999/apply", json={}).status_code == 404


def test_send_twice_conflicts(client):  # noqa: F811
    job_id, first = _send(client)
    r = client.post(f"/api/jobs/{job_id}/apply", json={})
    assert r.status_code == 409 and r.json["application_id"] == first["id"]
    assert r.json["error"] == "This job already has an application in progress."
    assert [v["id"] for v in store.list_versions(job_id=job_id)] == [first["version_id"]]
    store.update_application(first["id"], status="submitted")
    r = client.post(f"/api/jobs/{job_id}/apply", json={})
    assert r.status_code == 409 and r.json["error"] == "This job's application was already sent."
    assert client.post(f"/api/jobs/{job_id}/apply", json={"dry_run": True}).status_code == 201


def test_approve_learns_and_queues(client):  # noqa: F811
    _, app = _send(client)
    _in_review(app["id"])
    r = client.post(f"/api/applications/{app['id']}/approve", json={"answers": [
        {"qid": "notice", "value": "30", "save": "bank"}, {"qid": "sponsor", "value": "No", "save": "job"}]})
    assert r.status_code == 200 and r.json["status"] == "approved"
    assert [(a["value"], a["known"], a["save"]) for a in r.json["answers"]] == [
        ("Test", True, ""), ("30", True, "bank"), ("No", True, "job"), ("", True, "")]
    notice = next(f for f in bank.load() if f["key"] == "notice_period")
    assert notice["value"] == "30" and notice["confirmed"] and "Notice period in days" in notice["aliases"]
    sponsor = next(f for f in bank.load() if f["key"] == "sponsorship")
    assert not sponsor["confirmed"]


def test_approve_requires_review_and_answers(client):  # noqa: F811
    _, app = _send(client)
    url = f"/api/applications/{app['id']}/approve"
    r = client.post(url, json={"answers": []})
    assert r.status_code == 409 and r.json["error"] == "Only an application waiting for review can be approved."
    _in_review(app["id"])
    r = client.post(url, json={"answers": []})
    assert r.status_code == 400 and r.json["error"] == "Answer every required question first."
    r = client.post(url, json={"answers": [{"qid": "notice", "value": "30"}, {"qid": "sponsor", "value": "Maybe"}]})
    assert r.status_code == 400 and "Maybe" in r.json["error"]
    r = client.post(url, json={"answers": [{"qid": "notice", "value": "30", "save": "everywhere"}]})
    assert r.status_code == 400
    assert store.get_application(app["id"])["status"] == "review"


def test_cancel_retry_here(client):  # noqa: F811
    job_id, app = _send(client)
    base = f"/api/applications/{app['id']}"
    r = client.post(f"{base}/cancel")
    assert r.status_code == 200 and r.json["status"] == "cancelled"
    assert client.post(f"{base}/cancel").status_code == 409
    assert client.post(f"{base}/retry").json["status"] == "queued"
    store.update_application(app["id"], status="submitting")
    r = client.post(f"{base}/cancel")
    assert r.status_code == 409 and r.json["error"] == "It is being sent right now."
    store.update_application(app["id"], status="failed")
    r = client.post(f"{base}/here")
    assert (r.json["status"], r.json["attended"]) == ("queued", True)
    store.update_application(app["id"], status="needs_you", answers=[_a("first_name", "Test", known=True)])
    assert client.post(f"{base}/here").json["status"] == "approved"
    store.update_application(app["id"], status="review")
    assert client.post(f"{base}/retry").status_code == 409
    store.update_application(app["id"], status="cancelled")
    other = client.post(f"/api/jobs/{job_id}/apply", json={}).json
    r = client.post(f"{base}/retry")
    assert r.status_code == 409 and r.json["application_id"] == other["id"]
    assert client.post("/api/applications/999999/retry").status_code == 404


def test_retry_never_resends_a_sent_job(client):  # noqa: F811
    job_id, app = _send(client)
    store.update_application(app["id"], status="failed")
    dry = client.post(f"/api/jobs/{job_id}/apply", json={"dry_run": True}).json
    store.update_application(dry["id"], status="filled")
    store.update_application(app["id"], status="unsure")
    other = store.create_application(job_id, app["version_id"], mode="auto", dry_run=True)
    store.update_application(other["id"], status="failed")
    store.update_application(app["id"], status="submitted")
    r = client.post(f"/api/applications/{other['id']}/retry")
    assert r.status_code == 200  # a dry run may run again
    store.update_application(other["id"], status="failed", dry_run=False)
    r = client.post(f"/api/applications/{other['id']}/retry")
    assert r.status_code == 409 and r.json["error"] == "This job's application was already sent."


def test_mark_sent_marks_the_job(client):  # noqa: F811
    job_id, app = _send(client)
    base = f"/api/applications/{app['id']}"
    assert client.post(f"{base}/mark-sent").status_code == 409
    store.update_application(app["id"], status="unsure")
    r = client.post(f"{base}/mark-sent")
    assert r.status_code == 200 and r.json["status"] == "submitted" and r.json["submitted_at"]
    assert store.get_job(job_id)["sent_version_id"] == app["version_id"]
    store.update_application(app["id"], status="unsure")
    r = client.post(f"{base}/submit-again")
    assert (r.json["status"], r.json["attended"]) == ("approved", True)


def test_input_only_while_waiting_for_code(client, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(worker, "send", lambda *args: sent.append(args))
    _, app = _send(client)
    url = f"/api/applications/{app['id']}/input"
    assert client.post(url, json={"code": "123456"}).status_code == 409
    store.update_application(app["id"], status="preparing", waiting_for="code")
    assert client.post(url, json={"code": "12"}).status_code == 400
    assert client.post(url, json={"code": "12 34; rm"}).status_code == 400
    r = client.post(url, json={"code": " A1b2C3 "})
    assert r.status_code == 200 and sent == [(app["id"], "code", "A1b2C3")]


def test_settings_validation(client):  # noqa: F811
    assert client.get("/api/apply/settings").json == {"mode": "auto", "show_browser": True}
    r = client.put("/api/apply/settings", json={"mode": "review"})
    assert r.status_code == 200 and r.json == {"mode": "review", "show_browser": True}
    assert client.put("/api/apply/settings", json={"mode": "sometimes"}).status_code == 400
    assert client.put("/api/apply/settings", json={"show_browser": "yes"}).status_code == 400
    assert client.put("/api/apply/settings", json={"show_browser": False}).json == {"mode": "review",
                                                                                   "show_browser": False}


def test_shot_is_png(client):  # noqa: F811
    _, app = _send(client)
    store.update_application(app["id"], status="review")
    event = store.add_event(app["id"], "filled", "Filled, not sent.", b"\x89PNG data")
    r = client.get(f"/api/applications/{app['id']}/events/{event}/shot")
    assert r.status_code == 200 and r.mimetype == "image/png" and r.data == b"\x89PNG data"
    assert client.get(f"/api/applications/{app['id']}/events/{event + 1}/shot").status_code == 404
    got = client.get(f"/api/applications/{app['id']}").json
    assert got["events"][-1]["has_shot"] and "shot" not in got["events"][-1]
    listing = client.get("/api/applications").json
    assert listing["needs_you"] == 1 and listing["applications"][0]["id"] == app["id"]
    assert client.get("/api/applications/999999").status_code == 404
