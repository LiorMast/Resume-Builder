"""The worker: claiming and running applications, commands from the API, and the off switch (needs Postgres)."""
import datetime as dt
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend import store
from backend.apply import driver, runner, timing, worker
from backend.apply.browser import BUSY, BrowserBusy
from backend.apply.driver import PlaywrightSession
from backend.apply.model import AGAIN, BY_HAND
from tests.fake_browser import FakeDriver, FakeSession
from tests.test_apply_browser import FORM, chromium, playwright  # noqa: F401  (skips without Chromium)
from tests.test_apply_runner import FIX, KNOWN, URL, in_batch, new_app, seeded  # noqa: F401  (seeded: the runner tests' data)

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


def test_waiting_for_you_is_ended_only_well_past_the_time_you_are_given(monkeypatch):
    """The page is asked meanwhile whether you are done, and it may stop answering."""
    now, killed = [0.0], []
    monkeypatch.setattr(timing, "clock", lambda: now[0])
    monkeypatch.setattr(worker, "_current", 43)
    monkeypatch.setattr(worker._browser, "kill", lambda: killed.append(now[0]))
    with timing.run(43), pytest.raises(timing.Hung), timing.step("waiting for you"):
        now[0] += runner.CHALLENGE_WAIT + worker.STEP_LIMIT
        worker.end_a_hung_step()
        assert killed == []
        now[0] += 1
        worker.end_a_hung_step()
    assert killed


class StuckWhenFilled(PlaywrightSession):
    """Its page stops answering as the app starts to fill it. Only from then on is Playwright's limit short: however
    long Chrome and the form took until there, it is the filling that runs into it."""
    def fill(self, *args):
        with self.page.expect_console_message(lambda said: said.text == "stuck"):
            self.page.evaluate("() => { setTimeout(() => { console.log('stuck'); while (true) {} }) }")
        self.page.set_default_timeout(1000)
        super().fill(*args)


@pytest.mark.browser
def test_a_page_that_hangs_while_it_is_filled_gets_its_second_try_and_no_fix(tmp_path, monkeypatch,
                                                                             chromium):  # noqa: F811
    """Playwright's own limit ends the filling, so it is the look at the page after it that the watchdog has to end."""
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    monkeypatch.setattr(driver, "PlaywrightSession", StuckWhenFilled)
    monkeypatch.setattr(worker, "HEARTBEAT", 0.1)
    monkeypatch.setitem(worker.LIMITS, "picture", 1)
    app_id, repaired, stop = in_batch(), [], threading.Event()
    store.update_job(store.get_application(app_id)["job_id"], apply_url=FORM.as_uri())

    def work():
        context = worker.context()
        context.recover = lambda app, context, failure: repaired.append(failure) or failure
        try:
            worker.run_once(context)
            assert worker._browser._session.chrome.process.wait(10)  # it was ended
        finally:
            worker._browser.close()
            shutil.rmtree(context.folder)
    threading.Thread(target=worker._beat, args=(stop,), daemon=True).start()
    try:
        with ThreadPoolExecutor(1) as pool:  # as in the worker: this thread has the tests' Playwright
            pool.submit(work).result(60)
    finally:
        stop.set()
    got = store.get_application(app_id)
    assert (got["status"], got["turn"], repaired) == ("queued", AGAIN, [])
    assert "stopped answering (picture)" in got["error"] and "Timeout 1000ms exceeded" in got["error"]


@pytest.mark.parametrize("meanwhile", [dict(status="cancelled"), dict(status="queued", turn=BY_HAND)])
def test_what_you_did_while_the_resume_was_built_holds_at_a_busy_browser(tmp_path, monkeypatch, meanwhile):
    app_id = in_batch()
    build = runner.resumes.build

    def build_while_you_click(job, client):
        store.update_application(app_id, **meanwhile)  # Cancel, or Retry after it
        return build(job, client)
    monkeypatch.setattr(runner.resumes, "build", build_while_you_click)
    with pytest.raises(BrowserBusy):
        worker.run_once(ctx(tmp_path, BusyDriver()))
    got = store.get_application(app_id)
    assert {name: got[name] for name in meanwhile} == meanwhile and got["needs"] == ""


def test_a_busy_browser_keeps_you_watching(tmp_path):
    app = queued(attended=True)
    with pytest.raises(BrowserBusy):
        worker.run_once(ctx(tmp_path, BusyDriver()))
    assert store.get_application(app["id"])["attended"] is True


class Dies(BaseException):
    """The app's process ending: nothing in it gets to write."""


class FillSession(FakeSession):
    """Its fill ends with `error`, the form perhaps sent already."""
    def __init__(self, error):
        super().__init__(KNOWN)
        self.error = error

    def fill(self, questions, answers, files):
        raise self.error


def test_a_repaired_run_cut_off_while_filling_is_unsure_after_a_restart(tmp_path):
    app = queued(fix=FIX)
    with pytest.raises(Dies):
        worker.run_once(ctx(tmp_path, FakeDriver([FillSession(Dies())])))
    store.repair_stale(dt.timedelta(0))
    assert store.get_application(app["id"])["status"] == "unsure"


def test_an_error_of_the_apps_own_after_a_fix_filled_leaves_it_unsure(tmp_path):
    def broken(app, ctx, failure):
        raise RuntimeError("a bug")
    app = queued(fix=FIX)
    context = ctx(tmp_path, FakeDriver([FillSession(RuntimeError("the page broke"))]))
    context.recover = broken
    assert worker.run_once(context) is True
    got = store.get_application(app["id"])
    assert (got["status"], got["needs"]) == ("unsure", runner.NO_CONFIRMATION)


def test_a_cancel_made_just_before_a_fix_fills_holds(tmp_path):
    app = queued(fix=FIX)

    class CancelledAtTheLastLook(FakeSession):
        def values(self):
            store.update_application(app["id"], status="cancelled")
            return super().values()
    session = CancelledAtTheLastLook(KNOWN)
    assert worker.run_once(ctx(tmp_path, FakeDriver([session]))) is True
    assert store.get_application(app["id"])["status"] == "cancelled"
    assert session.filled_with is None and not session.submitted


@pytest.fixture
def started(monkeypatch):
    """The worker really started by kick(), in its own thread, with nothing to wait for once idle."""
    monkeypatch.setenv("APPLY_WORKER", "1")
    for name, value in dict(IDLE_EXIT=0, IDLE_SLEEP=0.01, PAUSE=(0, 0)).items():
        monkeypatch.setattr(worker, name, value)
    monkeypatch.setattr(store, "repair_stale", lambda age: None)


def until(what, seconds=3):
    deadline = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.01)


def test_a_kick_while_the_loop_is_ending_is_not_lost(started, monkeypatch):
    seen, closing, go = [], threading.Event(), threading.Event()

    class SlowToClose:
        def close(self):
            closing.set()
            go.wait(5)
            seen.append(("closed", threading.current_thread()))

    def run_once(ctx):
        seen.append(("round", threading.current_thread()))
        return False
    monkeypatch.setattr(worker, "_browser", SlowToClose())
    monkeypatch.setattr(worker, "run_once", run_once)
    worker.kick()
    try:
        assert closing.wait(3)
        worker.kick()  # something queued while Chrome is still closing
    finally:
        go.set()
    until(lambda: len(seen) == 4 and not worker.is_running())
    assert [kind for kind, _ in seen] == ["round", "closed"] * 2  # never two threads at the browser
    assert seen[0][1] is not seen[2][1]


def test_the_recorder_gets_the_browser_while_an_error_is_waited_out(started, monkeypatch):
    monkeypatch.setattr(worker, "BUSY_WAIT", 30)
    failed = threading.Event()

    def run_once(ctx):
        if not failed.is_set():
            failed.set()
            raise RuntimeError("the database went away")
        return False
    monkeypatch.setattr(worker, "run_once", run_once)
    worker.kick()
    try:
        assert failed.wait(3)
        began = time.monotonic()
        assert worker.release_browser(5) is True and time.monotonic() - began < 2
    finally:
        worker.resume_browser()
    until(lambda: not worker.is_running())


def test_a_hold_that_keeps_failing_does_not_spin(loop, monkeypatch):
    paused, holds, slept = threading.Event(), [], []
    paused.set()

    def hold():
        holds.append(True)
        if len(holds) == 3:
            paused.clear()
        raise RuntimeError("Chrome would not close")
    monkeypatch.setattr(worker, "_paused", paused)
    monkeypatch.setattr(worker, "_hold_for_recorder", hold)
    monkeypatch.setattr(worker, "IDLE_SLEEP", 7)
    monkeypatch.setattr(worker.time, "sleep", slept.append)
    loop()
    assert slept[:2] == [7, 7]  # the third hold has been told to go on: its wait is not cut short


def test_a_failed_round_leaves_no_scratch_folder(loop, monkeypatch):
    real, folders = worker.context, []

    def context():
        made = real()
        folders.append(made.folder)
        return made
    monkeypatch.setattr(worker, "context", context)
    loop(BrowserBusy(BUSY), RuntimeError("the database went away"))
    assert len(folders) == 3 and not any(folder.exists() for folder in folders)
