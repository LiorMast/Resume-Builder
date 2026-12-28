"""Starting a batch: ticked feed postings become tracked jobs with applications in the send queue."""
import datetime as dt

import pytest

from backend import store
from backend.api.applications import ALREADY_SENT, IN_PROGRESS
from backend.api.batches import COULD_NOT_ADD, NO_LINK, NOT_THERE
from backend.apply import worker
from backend.apply.model import AGAIN, BY_HAND, IN_BATCH, LAST
from backend.feed import boards, data
from tests.test_api import _job, client  # noqa: F401  (the app with a profile, parts and keywords)

pytestmark = pytest.mark.usefixtures("db")


def posting(title, url, **kw):
    job = boards.manual_job(title, "Acme", url, "Haifa", "We use Python.")
    for name, value in kw.items():
        setattr(job, name, value)
    data.add_jobs([job])
    return job.id


def start(client, *ids):  # noqa: F811
    r = client.post("/api/batches", json={"postings": list(ids)})
    assert r.status_code == 201, r.json
    return r.json


def test_ticked_postings_join_the_queue_in_order(client, monkeypatch):  # noqa: F811
    kicks = []
    monkeypatch.setattr(worker, "kick", lambda: kicks.append(1))
    b, a = posting("B", "https://b.example/1", apply_url="https://b.example/form"), posting("A", "https://a.example/1")
    assert start(client, b, a) == {"batch": 1, "added": 2, "left_out": []}
    assert kicks == [1]
    apps = store.list_applications()[::-1]
    assert [(x["job_title"], x["status"], x["mode"], x["batch"], x["turn"], x["version_id"]) for x in apps] == [
        ("B", "queued", "auto", 1, IN_BATCH, None), ("A", "queued", "auto", 1, IN_BATCH, None)]
    job = store.get_job(apps[0]["job_id"])
    assert (job["company"], job["location"], job["posting"], job["apply_url"], job["links"][0]["url"]) == (
        "Acme", "Haifa", "We use Python.", "https://b.example/form", "https://b.example/1")


def test_linkedin_postings_go_last(client):  # noqa: F811
    start(client, posting("L", "https://www.linkedin.com/jobs/view/4100000001"))
    assert store.list_applications()[0]["turn"] == LAST


def test_a_job_you_track_is_used_again_under_any_of_its_links(client):  # noqa: F811
    jid = _job(client, url="https://other.example/7")["job"]["id"]
    ticked = posting("Dev", "https://a.example/1",
                     also_at=[{"source": "lever", "url": "https://other.example/7", "id": "x"}])
    assert start(client, ticked)["added"] == 1
    assert [a["job_id"] for a in store.list_applications()] == [jid] and len(store.list_jobs()) == 1


def test_what_cannot_be_sent_is_left_out_and_named(client):  # noqa: F811
    one, two = posting("One", "https://a.example/1"), posting("Two", "https://a.example/2")
    start(client, one, two)
    store.update_application(store.list_applications()[-1]["id"], status="submitted")
    assert start(client, one, two, "manual:gone") == {"batch": None, "added": 0, "left_out": [
        {"title": "One", "company": "Acme", "reason": ALREADY_SENT},
        {"title": "Two", "company": "Acme", "reason": IN_PROGRESS},
        {"title": "", "company": "", "reason": NOT_THERE}]}


def test_a_job_marked_as_sent_by_hand_is_not_applied_to_again(client):  # noqa: F811
    jid = _job(client, url="https://a.example/1")["job"]["id"]
    store.update_job(jid, sent_at=dt.datetime.now(dt.UTC))
    assert start(client, posting("Dev", "https://a.example/1"))["left_out"] == [
        {"title": "Dev", "company": "Acme", "reason": ALREADY_SENT}]
    assert store.list_applications() == []


def test_a_job_sent_under_another_of_the_links_is_not_applied_to_again(client):  # noqa: F811
    _job(client, url="https://a.example/1")
    sent = _job(client, url="https://other.example/7")["job"]["id"]
    store.update_job(sent, sent_at=dt.datetime.now(dt.UTC))
    ticked = posting("Dev", "https://a.example/1",
                     also_at=[{"source": "lever", "url": "https://other.example/7", "id": "x"}])
    assert [x["reason"] for x in start(client, ticked)["left_out"]] == [ALREADY_SENT]
    assert store.list_applications() == []


def two_jobs(client):  # noqa: F811
    """A posting tracked twice: the first job under its address, the second under another board's."""
    first = _job(client, url="https://a.example/1")["job"]["id"]
    second = _job(client, url="https://other.example/7")["job"]["id"]
    ticked = posting("Dev", "https://a.example/1",
                     also_at=[{"source": "lever", "url": "https://other.example/7", "id": "x"}])
    return first, second, ticked


def application(job_id, status, dry_run=False):
    app = store.create_application(job_id, None, mode="review", dry_run=dry_run)
    store.update_application(app["id"], status=status)


@pytest.mark.parametrize("status", ["queued", "review", "needs_you"])
def test_an_application_in_progress_under_another_link_leaves_the_posting_out(client, status):  # noqa: F811
    _, second, ticked = two_jobs(client)
    application(second, status)
    assert start(client, ticked)["left_out"] == [{"title": "Dev", "company": "Acme", "reason": IN_PROGRESS}]
    assert len(store.list_applications()) == 1


def test_an_unsure_send_still_counts_after_a_dry_run(client):  # noqa: F811
    _, second, ticked = two_jobs(client)
    application(second, "unsure")
    application(second, "filled", dry_run=True)
    assert [x["reason"] for x in start(client, ticked)["left_out"]] == [ALREADY_SENT]
    assert len(store.list_applications()) == 2


def test_sent_is_the_reason_over_in_progress(client):  # noqa: F811
    first, second, ticked = two_jobs(client)
    application(first, "queued")
    application(second, "submitted")
    assert [x["reason"] for x in start(client, ticked)["left_out"]] == [ALREADY_SENT]


def test_a_job_added_by_its_form_link_is_used_again(client):  # noqa: F811
    jid = _job(client, url="https://a.example/form")["job"]["id"]
    assert start(client, posting("Dev", "https://a.example/1", apply_url="https://a.example/form"))["added"] == 1
    assert [a["job_id"] for a in store.list_applications()] == [jid] and len(store.list_jobs()) == 1


FORM = "https://www.comeet.com/jobs/acme/11.111/dev/22.222"


def two_postings():
    """The same job posted twice: on the company's own page, which names the form, and as the form itself."""
    return posting("On the site", "https://acme.example/careers/dev", apply_url=FORM), posting("The form", FORM)


@pytest.mark.parametrize("first", [0, 1], ids=["site first", "form first"])
def test_one_form_is_applied_to_once_in_a_batch(client, first):  # noqa: F811
    ids = two_postings()
    out = start(client, ids[first], ids[1 - first])
    assert out["added"] == 1 and [x["reason"] for x in out["left_out"]] == [IN_PROGRESS]
    assert len(store.list_applications()) == len(store.list_jobs()) == 1


@pytest.mark.parametrize("first", [0, 1], ids=["site first", "form first"])
@pytest.mark.parametrize("by_hand", [False, True], ids=["by the app", "by hand"])
def test_a_form_sent_earlier_is_not_applied_to_again(client, first, by_hand):  # noqa: F811
    ids = two_postings()
    start(client, ids[first])
    [app] = store.list_applications()
    if by_hand:
        store.update_application(app["id"], status="cancelled")
        store.update_job(app["job_id"], sent_at=dt.datetime.now(dt.UTC))
    else:
        store.update_application(app["id"], status="submitted")
    assert [x["reason"] for x in start(client, ids[1 - first])["left_out"]] == [ALREADY_SENT]
    assert len(store.list_applications()) == 1


def test_a_job_you_track_is_used_again_under_its_forms_address(client):  # noqa: F811
    """One tracked under the posting's own link comes first, and a form address that can't be read is passed over."""
    store.create_job(title="Broken", apply_url="http://[")
    by_form = store.create_job(title="Dev", apply_url=FORM + "?utm_source=mail")
    on_site, form = two_postings()
    assert start(client, form)["added"] == 1
    assert [a["job_id"] for a in store.list_applications()] == [by_form]
    store.update_application(store.list_applications()[0]["id"], status="failed")
    by_link = _job(client, url="https://acme.example/careers/dev")["job"]["id"]
    assert start(client, on_site)["added"] == 1
    assert [a["job_id"] for a in store.list_applications()] == [by_link, by_form]


@pytest.mark.parametrize("status, reason", [("submitted", ALREADY_SENT), ("review", IN_PROGRESS), ("failed", None)])
def test_a_job_is_known_by_the_form_its_application_found(client, status, reason):  # noqa: F811
    """Added by its careers page, it has no form address of its own: only the run that looked for the form has it."""
    jid = _job(client, url="https://acme.example/careers/dev")["job"]["id"]
    app = store.create_application(jid, None, mode="auto", dry_run=False)
    store.update_application(app["id"], status=status, apply_url=FORM + "?utm_source=mail")
    out = start(client, posting("The form", FORM))
    assert [x["reason"] for x in out["left_out"]] == ([reason] if reason else [])
    assert [j["id"] for j in store.list_jobs()] == [jid]
    assert [a["job_id"] for a in store.list_applications()] == [jid] * (1 if reason else 2)


def test_a_posting_without_a_link_is_left_out(client):  # noqa: F811
    assert start(client, posting("Dev", "", apply_url="https://a.example/form")) == {
        "batch": None, "added": 0, "left_out": [{"title": "Dev", "company": "Acme", "reason": NO_LINK}]}
    assert store.list_jobs() == []


def test_one_posting_that_fails_does_not_stop_the_others(client, monkeypatch, caplog):  # noqa: F811
    kicks, create = [], store.create_application
    monkeypatch.setattr(worker, "kick", lambda: kicks.append(1))

    def failing(job_id, *args, **kw):
        if store.get_job(job_id)["title"] == "Two":
            raise RuntimeError("boom")
        return create(job_id, *args, **kw)

    monkeypatch.setattr(store, "create_application", failing)
    ids = [posting(name, f"https://a.example/{name}") for name in ("One", "Two", "Three")]
    assert start(client, *ids) == {"batch": 1, "added": 2, "left_out": [
        {"title": "Two", "company": "Acme", "reason": COULD_NOT_ADD}]}
    assert kicks == [1] and "boom" in caplog.text
    assert [a["job_title"] for a in store.list_applications()[::-1]] == ["One", "Three"]


@pytest.mark.parametrize("broken", [{"url": "http://["}, {"apply_url": "http://["}, {"apply_url": "javascript:x"},
                                    {"url": "mailto:jobs@example.com"}])
def test_a_link_the_app_refuses_leaves_only_that_posting_out(client, broken):  # noqa: F811
    bad = posting("Bad", broken.get("url", "https://a.example/1"), apply_url=broken.get("apply_url", ""))
    out = start(client, bad, posting("Good", "https://a.example/2"))
    assert out["added"] == 1 and [x["title"] for x in out["left_out"]] == ["Bad"] and out["left_out"][0]["reason"]
    assert [j["title"] for j in store.list_jobs()] == ["Good"]


def test_what_is_sent_later_joins_a_batch_still_at_work(client):  # noqa: F811
    assert start(client, posting("A", "https://a.example/1"))["batch"] == 1
    assert start(client, posting("B", "https://a.example/2"))["batch"] == 1


def test_the_mode_is_the_one_in_settings(client):  # noqa: F811
    client.put("/api/apply/settings", json={"mode": "review"})
    start(client, posting("A", "https://a.example/1"))
    assert store.list_applications()[0]["mode"] == "review"


def test_without_a_profile_nothing_is_created():
    from backend import create_app
    app = create_app()
    app.testing = True
    r = app.test_client().post("/api/batches", json={"postings": [posting("A", "https://a.example/1")]})
    assert (r.status_code, r.json["error"]) == (409, "There is no profile yet: import your files first "
                                                     "(flask import-files).")
    assert store.list_jobs() == [] and store.list_applications() == []


def in_batch(status, batch=1, turn=IN_BATCH):
    """An application in this state: its id."""
    app = store.create_application(store.create_job(title="Dev", company="Acme"), None, mode="auto", dry_run=False,
                                   batch=batch, turn=turn)
    store.update_application(app["id"], status=status, needs="Something to say", waiting_for="code")
    return app["id"]


def stop(client, batch):  # noqa: F811
    r = client.post(f"/api/batches/{batch}/stop", json={})
    return r.status_code, r.json


def test_stop_cancels_what_still_waits_for_its_turn(client):  # noqa: F811
    waiting = [in_batch("queued"), in_batch("approved"), in_batch("queued", turn=AGAIN)]
    status, answer = stop(client, 1)
    assert status == 200 and sorted(answer["cancelled"]) == waiting
    for app_id in waiting:
        got = store.get_application(app_id)
        assert (got["status"], got["needs"], got["waiting_for"]) == ("cancelled", "", "")
        assert [(e["kind"], e["message"]) for e in store.list_events(app_id)] == [("cancelled", "Cancelled.")]


@pytest.mark.parametrize("status, turn", [("preparing", AGAIN), ("submitting", AGAIN), ("review", IN_BATCH),
                                          ("needs_you", IN_BATCH), ("unsure", IN_BATCH), ("submitted", IN_BATCH),
                                          ("failed", IN_BATCH), ("cancelled", IN_BATCH)])
def test_stop_leaves_what_started_or_ended(client, status, turn):  # noqa: F811
    """Only the turn of one under way changes: should it fail, it doesn't go back in the queue."""
    app_id = in_batch(status)
    assert stop(client, 1) == (200, {"cancelled": []})
    got = store.get_application(app_id)
    assert (got["status"], got["turn"], got["needs"], got["waiting_for"]) == (status, turn, "Something to say", "code")
    assert store.list_events(app_id) == []


def test_stop_leaves_other_batches_and_what_you_sent_by_hand(client):  # noqa: F811
    others = [in_batch("queued", batch=1), in_batch("preparing", batch=1), in_batch("queued", None, BY_HAND),
              in_batch("preparing", None, BY_HAND)]
    before = [store.get_application(i) for i in others]
    assert stop(client, 2) == (200, {"cancelled": []})
    assert [store.get_application(i) for i in others] == before


@pytest.mark.parametrize("bad", [{}, {"postings": []}, {"postings": "x"}, {"postings": [1]}])
def test_a_batch_needs_postings(client, bad):  # noqa: F811
    assert client.post("/api/batches", json=bad).status_code == 400
