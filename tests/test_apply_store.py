"""Applications in the database: one active per job, claiming work, repairing stale runs, events (needs Postgres)."""
import datetime as dt
import threading
import time

import pytest

from sqlalchemy import update

from backend import cli, store
from backend.apply.model import AGAIN, IN_BATCH, LAST
from backend.db import applications, engine

pytestmark = pytest.mark.usefixtures("db")


def _job_and_version(title="Dev"):
    job_id = store.create_job(title=title, company="Acme")
    version = store.save_version(job_id, {"id": f"c-{title}", "title": title, "posting": "", "posting_keywords": [],
                                          "resume": {}})
    return job_id, version["id"]


def _ago(minutes: int) -> dt.datetime:
    return dt.datetime.now(dt.UTC) - dt.timedelta(minutes=minutes)


def test_create_and_get_application():
    job_id, version_id = _job_and_version()
    app = store.create_application(job_id, version_id, mode="auto", dry_run=False)
    assert (app["status"], app["mode"], app["dry_run"], app["attended"]) == ("queued", "auto", False, False)
    got = store.get_application(app["id"])
    assert got["job_title"] == "Dev" and got["company"] == "Acme" and got["questions"] == []
    assert got["version_id"] == version_id and got["needs"] == "" and got["waiting_for"] == ""


def test_one_active_application_per_job():
    job_id, v = _job_and_version()
    first = store.create_application(job_id, v, mode="auto", dry_run=False)
    with pytest.raises(store.ApplicationActive) as e:
        store.create_application(job_id, v, mode="auto", dry_run=True)
    assert e.value.app_id == first["id"] and not e.value.sent
    store.update_application(first["id"], status="submitted")
    with pytest.raises(store.ApplicationActive) as e:
        store.create_application(job_id, v, mode="review", dry_run=False)
    assert e.value.app_id == first["id"] and e.value.sent
    assert store.create_application(job_id, v, mode="auto", dry_run=True)["dry_run"] is True


def test_the_database_refuses_a_second_active_application():
    """Two Send clicks at once both pass the check; the partial unique index still keeps one."""
    job_id, v = _job_and_version()
    first = store.create_application(job_id, v, mode="auto", dry_run=False)
    store.update_application(first["id"], status="failed")
    second = store.create_application(job_id, v, mode="auto", dry_run=False)
    with pytest.raises(store.ApplicationActive):
        store.update_application(first["id"], status="queued")
    assert store.get_application(second["id"])["status"] == "queued"


def test_claim_order_and_states():
    ids = []
    for title, status, attended in (("A", "queued", False), ("B", "approved", False), ("C", "queued", True)):
        job_id, v = _job_and_version(title)
        app = store.create_application(job_id, v, mode="auto", dry_run=False)
        store.update_application(app["id"], status=status, attended=attended)
        ids.append(app["id"])
    a, b, c = ids
    claims = [store.claim_application() for _ in range(3)]
    assert [(x["id"], x["status"]) for x in claims] == [(c, "preparing"), (b, "submitting"), (a, "preparing")]
    assert store.claim_application() is None
    assert store.get_application(c)["heartbeat_at"] is not None


def test_repair_stale():
    ids = []
    for title, status, minutes in (("P", "preparing", 5), ("S", "submitting", 5), ("F", "preparing", 0)):
        job_id, v = _job_and_version(title)
        app = store.create_application(job_id, v, mode="auto", dry_run=False)
        store.update_application(app["id"], status=status, heartbeat_at=_ago(minutes))
        ids.append(app["id"])
    assert store.repair_stale(dt.timedelta(minutes=2)) == 2
    assert [store.get_application(i)["status"] for i in ids] == ["queued", "unsure", "preparing"]
    assert "Check whether it was sent" in store.get_application(ids[1])["needs"]


def test_events_and_shots():
    job_id, v = _job_and_version()
    app_id = store.create_application(job_id, v, mode="auto", dry_run=False)["id"]
    other_job, v2 = _job_and_version("Other")
    other_app_id = store.create_application(other_job, v2, mode="auto", dry_run=False)["id"]
    store.add_event(app_id, "queued", "Queued")
    eid = store.add_event(app_id, "filled", "Filled the form", shot=b"\x89PNG")
    events = store.list_events(app_id)
    assert [e["kind"] for e in events] == ["queued", "filled"]
    assert events[1]["has_shot"] is True and events[0]["has_shot"] is False and "shot" not in events[1]
    assert store.event_shot(app_id, eid) == b"\x89PNG" and store.event_shot(other_app_id, eid) is None


def test_jobs_carry_apply_url_and_latest_application():
    job_id, v = _job_and_version()
    store.update_job(job_id, apply_url="https://jobs.lever.co/acme/1/apply")
    old = store.create_application(job_id, v, mode="auto", dry_run=True)
    store.update_application(old["id"], status="filled")
    app_id = store.create_application(job_id, v, mode="auto", dry_run=False)["id"]
    [row] = store.list_jobs()
    assert row["apply_url"].endswith("/apply") and row["application"] == {"id": app_id, "status": "queued"}
    assert store.get_job(job_id)["application"] == {"id": app_id, "status": "queued"}
    [listed, _] = store.list_applications()
    assert listed["id"] == app_id and listed["job_title"] == "Dev" and "answers" not in listed


def test_deleting_a_job_deletes_its_applications():
    job_id, v = _job_and_version()
    app_id = store.create_application(job_id, v, mode="auto", dry_run=False)["id"]
    store.add_event(app_id, "queued", "Queued")
    store.delete_job(job_id)
    assert store.get_application(app_id) is None


def test_clear_all_and_export_leave_no_apply_data(tmp_path):
    job_id, v = _job_and_version()
    store.create_application(job_id, v, mode="auto", dry_run=False)
    store.put_doc("field_bank", [{"key": "id_number", "value": "123456789"}])
    store.put_doc("recipes", {"recorded": [], "trusted": {}})
    cli.export_files(tmp_path, echo=lambda *_: None)
    assert not list(tmp_path.rglob("*field_bank*")) and not list(tmp_path.rglob("*recipes*"))
    assert not any("123456789" in p.read_text("utf-8", errors="ignore") for p in tmp_path.rglob("*") if p.is_file())
    store.clear_all()
    assert store.list_applications() == []


def _in_queue(title, status="queued", attended=False, **kw):
    job_id, v = _job_and_version(title)
    app = store.create_application(job_id, v, mode="auto", dry_run=False, **kw)
    store.update_application(app["id"], status=status, attended=attended)
    return app["id"]


def test_the_queue_takes_turns():
    again = _in_queue("again", "approved", batch=1, turn=AGAIN)  # last, though you approved it
    linkedin = _in_queue("linkedin", batch=1, turn=LAST)
    first, second = _in_queue("first", batch=1, turn=IN_BATCH), _in_queue("second", batch=1, turn=IN_BATCH)
    by_hand = _in_queue("by hand")
    approved = _in_queue("approved", "approved", batch=1, turn=IN_BATCH)
    here = _in_queue("here", attended=True, batch=1, turn=LAST)
    assert [store.claim_application()["id"] for _ in range(7)] == [here, approved, by_hand, first, second, linkedin,
                                                                   again]


def test_a_batch_is_joined_while_it_has_work_left():
    assert store.next_batch() == 1
    a = _in_queue("a", batch=1, turn=IN_BATCH)
    _in_queue("b", "review", batch=1, turn=IN_BATCH)  # waits for you: no work of the app's
    for status, number in (("queued", 1), ("preparing", 1), ("approved", 1), ("submitting", 1), ("submitted", 2),
                           ("failed", 2)):
        store.update_application(a, status=status)
        assert store.next_batch() == number, status


def test_stopping_a_batch_leaves_a_job_that_starts_at_that_moment():
    """The worker's claim is not committed yet when Stop looks: Stop waits for it, and then finds the job started."""
    app_id, waiting = _in_queue("starts", batch=1, turn=IN_BATCH), _in_queue("waits", batch=1, turn=IN_BATCH)
    cancelled = []
    stop = threading.Thread(target=lambda: cancelled.extend(store.stop_batch(1)))
    with engine().begin() as c:
        c.execute(update(applications).where(applications.c.id == app_id).values(status="preparing"))
        stop.start()
        time.sleep(0.3)
        assert cancelled == []  # it waits
    stop.join(10)
    got = store.get_application(app_id)
    assert (cancelled, got["status"], got["turn"]) == ([waiting], "preparing", AGAIN)


def test_a_batch_application_starts_without_a_version():
    app = store.create_application(store.create_job(title="Dev"), None, mode="auto", dry_run=False, batch=3, turn=LAST)
    assert (app["version_id"], app["batch"], app["turn"]) == (None, 3, LAST)
    assert store.list_applications()[0]["batch"] == 3
