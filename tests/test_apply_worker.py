"""The worker: claiming and running applications, commands from the API, and the off switch (needs Postgres)."""
import shutil
import threading
import time

import pytest

from backend import store
from backend.apply import runner, timing, worker
from backend.apply.browser import BUSY, BrowserBusy
from tests.fake_browser import FakeDriver, FakeSession
from tests.test_apply_runner import KNOWN, URL, new_app, seeded  # noqa: F401  (seeded: the runner tests' data)

pytestmark = pytest.mark.usefixtures("db")


def ctx(tmp_path, driver):
    return runner.Context(driver=driver, client=lambda: None, wait=lambda app_id, what, seconds: None,
                          folder=tmp_path)


def queued(**fields):
    app = new_app()  # claimed by new_app: put it back in the queue for run_once to claim
    store.update_application(app["id"], status=fields.pop("status", "queued"), **fields)
    return app


def test_run_once_claims_and_runs(tmp_path):
    app = queued()
    session = FakeSession(KNOWN)
    assert worker.run_once(ctx(tmp_path, FakeDriver([session]))) is True
    assert store.get_application(app["id"])["status"] == "submitted" and session.closed


def test_run_once_returns_false_when_idle(tmp_path):
    assert worker.run_once(ctx(tmp_path, FakeDriver([]))) is False


class BusyDriver:
    def open(self, recipe_key, url, *, headed, fix=None):
        raise BrowserBusy(BUSY)


def test_busy_browser_puts_the_application_back(tmp_path):
    app = queued()
    with pytest.raises(BrowserBusy):
        worker.run_once(ctx(tmp_path, BusyDriver()))
    got = store.get_application(app["id"])
    assert (got["status"], got["needs"]) == ("queued", BUSY)
    store.update_application(app["id"], status="approved", answers=[])
    with pytest.raises(BrowserBusy):
        worker.run_once(ctx(tmp_path, BusyDriver()))
    assert store.get_application(app["id"])["status"] == "approved"


def test_send_code_reaches_wait():
    context = worker.context()
    try:
        worker.send(7, "code", "42")
        assert context.wait(7, "code", 1) == "code:42"
        worker.send(8, "code", "99")
        assert context.wait(7, "code", 0.05) is None
        worker.send(7, "cancel")
        assert context.wait(7, "captcha", 1) == "cancel"
        assert context.folder.is_dir() and context.client is not None
    finally:
        shutil.rmtree(context.folder)


def test_kick_is_a_no_op_when_disabled():
    worker.kick()
    assert not worker.is_running()


def test_release_browser_when_idle():
    assert worker.release_browser(0.1) is True
    worker.resume_browser()
    assert not worker.is_running()


def test_the_ai_client_for_applying_gives_up_quickly(monkeypatch):
    made = {}
    monkeypatch.setattr("tools.llm.make_client", lambda provider, **kw: made.update(provider=provider, **kw) or "c")
    assert worker._client() == "c"
    assert made["timeout"] == worker.AI_TIMEOUT == 45 and made["max_retries"] == 1
    assert made["provider"] == "claude"  # nothing chosen in Settings
    store.put_doc("llm_provider", "groq")
    assert worker._client() == "c" and made["provider"] == "groq"


def test_looking_into_a_reported_failure_runs_in_the_background(monkeypatch):
    monkeypatch.setenv("APPLY_WORKER", "1")
    began, go, asked = threading.Event(), threading.Event(), []

    def reported(app, details):
        asked.append((app, details))
        began.set()
        go.wait(5)
        raise RuntimeError("odd")  # whatever happens, it is over
    monkeypatch.setattr(worker.healing, "reported", reported)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    worker.look_into({"id": 7}, "No email came.")
    assert began.wait(5) and worker.is_looking_into(7) and not worker.is_looking_into(8)
    go.set()
    deadline = time.monotonic() + 5
    while worker.is_looking_into(7) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not worker.is_looking_into(7) and asked == [({"id": 7}, "No email came.")]


def test_nothing_is_looked_into_when_the_worker_is_off(monkeypatch):
    monkeypatch.setattr(worker.healing, "reported", lambda *a: pytest.fail("asked Claude"))
    worker.look_into({"id": 7}, "No email came.")
    assert not worker.is_looking_into(7)


def test_only_a_page_that_hangs_is_ended(monkeypatch):
    now, killed = [0.0], []
    monkeypatch.setattr(timing, "clock", lambda: now[0])
    monkeypatch.setattr(worker, "_current", 43)
    monkeypatch.setattr(worker._browser, "kill", lambda: killed.append(now[0]))
    with timing.run(43):
        with timing.step("Claude's diagnosis"):  # it has a limit of its own
            now[0] += 2 * worker.STEP_LIMIT
            worker.end_a_hung_step()
        with pytest.raises(timing.Hung), timing.step("fill"):
            now[0] += worker.STEP_LIMIT
            worker.end_a_hung_step()
            assert killed == []
            now[0] += 1
            worker.end_a_hung_step()
            worker.end_a_hung_step()
            assert len(killed) == 1 and worker.doing() == {"id": 43, "step": "fill", "seconds": 601}
    assert worker.doing() is None


@pytest.mark.parametrize("broken", ["heartbeat", "end_a_hung_step"])
def test_a_beat_that_fails_at_one_thing_still_does_the_other(monkeypatch, broken):
    done = []

    def does(name):
        def call(*args):
            done.append(name)
            if name == broken:
                raise RuntimeError("broken")
        return call

    class TwoBeats:
        left = 2

        def wait(self, seconds):
            self.left -= 1
            return self.left < 0
    monkeypatch.setattr(worker, "_current", 43)
    monkeypatch.setattr(store, "heartbeat", does("heartbeat"))
    monkeypatch.setattr(worker, "end_a_hung_step", does("end_a_hung_step"))
    worker._beat(TwoBeats())
    assert done == ["heartbeat", "end_a_hung_step"] * 2


def test_a_hung_picture_is_ended_too(monkeypatch):
    now, killed = [0.0], []
    monkeypatch.setattr(timing, "clock", lambda: now[0])
    monkeypatch.setattr(worker, "_current", 43)
    monkeypatch.setattr(worker._browser, "kill", lambda: killed.append(True))
    with timing.run(43), pytest.raises(timing.Hung), timing.step("picture"):
        now[0] += worker.STEP_LIMIT + 1
        worker.end_a_hung_step()
    assert killed
