"""The worker: claiming and running applications, commands from the API, and the off switch (needs Postgres)."""
import shutil
import threading
import time

import pytest

from backend import store
from backend.apply import runner, timing, worker
from backend.apply.browser import BUSY, BrowserBusy
from tests.fake_browser import FakeDriver, FakeSession
from tests.test_apply_runner import KNOWN, URL, in_batch, new_app, seeded  # noqa: F401  (seeded: the runner tests' data)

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


@pytest.fixture
def loop(monkeypatch):
    """Runs the worker's loop until idle, each round being what `rounds` says: run_once's answer, or its error."""
    for name, value in dict(BUSY_WAIT=0, IDLE_EXIT=0, IDLE_SLEEP=0, PAUSE=(0, 0)).items():
        monkeypatch.setattr(worker, name, value)
    looks = []
    monkeypatch.setattr(store, "repair_stale", lambda age: looks.append(age))

    def run(*rounds):
        left = list(rounds)

        def run_once(ctx):
            turn = left.pop(0) if left else False
            if isinstance(turn, Exception):
                raise turn
            return turn
        monkeypatch.setattr(worker, "run_once", run_once)
        worker._loop()
        return left, len(looks)
    return run


def test_the_worker_goes_on_after_a_busy_browser_and_an_error(loop):
    left, looks = loop(BrowserBusy(BUSY), True, RuntimeError("the database went away"), True)
    assert left == [] and looks == 5  # it looks for cut-off jobs in every round


@pytest.mark.parametrize("broken", ["repair_stale", "context"])
def test_an_error_anywhere_in_a_round_is_waited_out(loop, monkeypatch, broken):
    where = store if broken == "repair_stale" else worker
    real, calls = getattr(where, broken), []

    def fails_once(*args):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError("the database went away")
        return real(*args)
    # loop's stand-in for repair_stale is in place by now, so `real` is that one
    monkeypatch.setattr(where, broken, fails_once)
    left, _ = loop(True)
    assert left == [] and len(calls) == 3


def test_waiting_for_a_busy_browser_is_not_being_idle(loop, monkeypatch):
    now = [0.0]

    def clock():
        now[0] += 1  # it moves on by itself, so that the idle worker ends
        return now[0]

    class LongWait(threading.Event):
        def wait(self, timeout=None):
            now[0] += 10 * worker.IDLE_EXIT
            return False
    monkeypatch.setattr(worker.time, "monotonic", clock)
    monkeypatch.setattr(worker, "IDLE_EXIT", 180)
    monkeypatch.setattr(worker, "_paused", LongWait())
    left, _ = loop(BrowserBusy(BUSY), False, True)
    assert left == []  # still there to find the browser free


@pytest.mark.parametrize("claimed, after, needs", [("queued", "failed", ""),
                                                   ("approved", "unsure", runner.NO_CONFIRMATION)])
def test_an_error_of_the_apps_own_ends_one_job_only(tmp_path, monkeypatch, claimed, after, needs):
    def broken(app, ctx):
        raise RuntimeError("a bug")
    monkeypatch.setattr(runner, "run", broken)
    app = queued(status=claimed, attended=True)
    assert worker.run_once(ctx(tmp_path, FakeDriver([]))) is True
    got = store.get_application(app["id"])
    assert (got["status"], got["error"], got["needs"], got["attended"]) == (after, "a bug", needs, False)
    assert [e["kind"] for e in store.list_events(app["id"])][-1] == after


@pytest.mark.parametrize("meanwhile", ["cancelled", "queued"])
def test_what_you_did_meanwhile_holds_after_an_error(tmp_path, monkeypatch, meanwhile):
    def broken(app, ctx):
        store.update_application(app["id"], status=meanwhile)
        raise RuntimeError("a bug")
    monkeypatch.setattr(runner, "run", broken)
    app = queued()
    assert worker.run_once(ctx(tmp_path, FakeDriver([]))) is True
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == (meanwhile, "")


def test_an_error_that_cannot_be_written_goes_on_to_the_loop(tmp_path, monkeypatch):
    def away(*args, **fields):
        raise RuntimeError("the database went away")

    def broken(app, ctx):
        monkeypatch.setattr(store, "update_application", away)
        raise RuntimeError("a bug")
    monkeypatch.setattr(runner, "run", broken)
    queued()
    with pytest.raises(RuntimeError, match="went away"):
        worker.run_once(ctx(tmp_path, FakeDriver([])))
    assert worker._current is None  # no more beats, so it is found as cut off


def test_one_jobs_trouble_never_holds_up_the_rest(tmp_path):
    jobs = [in_batch(name) for name in ("fails first", "needs a code", "fine")]
    driver = FakeDriver([FakeSession(KNOWN, fail_on="fill"), FakeSession(KNOWN, challenges=["code"]),
                         FakeSession(KNOWN), FakeSession(KNOWN)])
    while worker.run_once(ctx(tmp_path, driver)):
        pass
    first, code, fine = (store.get_application(i) for i in jobs)
    assert [a["status"] for a in (first, code, fine)] == ["submitted", "needs_you", "submitted"]
    assert fine["submitted_at"] < first["submitted_at"]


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
