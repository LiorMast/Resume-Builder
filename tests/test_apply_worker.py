"""The worker: claiming and running applications, commands from the API, and the off switch (needs Postgres)."""
import shutil

import pytest

from backend import store
from backend.apply import runner, worker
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
    def open(self, recipe_key, url, *, headed):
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
