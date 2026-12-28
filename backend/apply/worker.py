"""The background worker: one thread that owns the browser and runs waiting applications one at a time.

It starts on demand (kick) and stops after a minute with nothing to do. Requests from the web threads (cancel, an
emailed code) reach it through a queue it reads while it waits; the recorder borrows the browser profile with
release_browser / resume_browser. The heartbeat thread also ends a browser step that hangs.
"""
from __future__ import annotations

import datetime as dt
import os
import queue
import random
import shutil
import tempfile
import threading
import time
from pathlib import Path

from backend import store
from backend.apply import healing, runner, timing
from backend.apply.browser import BUSY, Browser, BrowserBusy
from backend.apply.driver import PlaywrightDriver

STALE = dt.timedelta(minutes=2)
HEARTBEAT = 30      # seconds
IDLE_SLEEP = 2      # seconds between looks for work
IDLE_EXIT = 60      # seconds with nothing to do before the thread ends
PAUSE = (3, 8)      # seconds between two applications
AI_TIMEOUT = 45     # seconds one AI request may take while an application waits on it (one retry after)
STEP_LIMIT = 600    # seconds a step in the browser may take before its page is taken to have stopped answering
# the steps that wait on the browser alone: the others (an AI request, you) have limits of their own
BROWSER_STEPS = ("start Chrome", "load page", "read questions", "fill", "next page", "submit", "captcha", "sign in",
                 "picture")

_browser = Browser()
_commands: queue.Queue = queue.Queue()
_lock = threading.Lock()
_thread: threading.Thread | None = None
_current: int | None = None
_paused = threading.Event()     # the recorder wants the browser profile
_released = threading.Event()   # ... and the worker has closed the browser
_looking: set[int] = set()      # applications you marked as failed, while Claude looks into why


def send(app_id: int, command: str, value: str = "") -> None:
    """Tell the running application something: "cancel", or "code" with the emailed code."""
    _commands.put((app_id, command, value))


def _wait(app_id: int, what: str, seconds: float) -> str | None:
    """The next command for this application ("cancel" or "code:<code>" when a code is awaited), None on timeout."""
    deadline = time.monotonic() + seconds
    while (left := deadline - time.monotonic()) > 0:
        try:
            target, command, value = _commands.get(timeout=left)
        except queue.Empty:
            return None
        if target != app_id:
            continue  # meant for an application that is no longer running
        if command == "cancel":
            return "cancel"
        if command == "code" and what == "code":
            return f"code:{value}"
    return None


def _client():
    from tools.llm import DEFAULT_PROVIDER, LLMUnavailable, make_client
    try:
        return make_client(store.get_doc("llm_provider", DEFAULT_PROVIDER), timeout=AI_TIMEOUT, max_retries=1)
    except LLMUnavailable:
        return None


def context() -> runner.Context:
    """The real context: Playwright over the shared browser, the configured AI, the command queue, a scratch folder,
    and the self-repair."""
    return runner.Context(driver=PlaywrightDriver(_browser), client=_client, wait=_wait,
                          folder=Path(tempfile.mkdtemp(prefix="resume-builder-apply-")), recover=healing.recover)


def run_once(ctx: runner.Context) -> bool:
    """Claim one application and run it; False when nothing is waiting. A busy browser profile puts the application
    back where it was (raising BrowserBusy so the loop stops)."""
    global _current
    app = store.claim_application()
    if app is None:
        return False
    _current = app["id"]
    try:
        runner.run(app, ctx)
    except BrowserBusy:
        store.update_application(app["id"], status="approved" if app["status"] == "submitting" else "queued",
                                 needs=BUSY)
        raise
    finally:
        _current = None
    return True


def run_in_foreground(app_id: int) -> None:
    """Run one application in this thread with the real context, then close the browser (the CLI's dry run)."""
    ctx = context()
    try:
        runner.run(store.get_application(app_id), ctx)
    finally:
        _browser.close()
        shutil.rmtree(ctx.folder, ignore_errors=True)


def doing() -> dict | None:
    """The running application's step under way: {"id", "step", "seconds"}; None when there is none."""
    app_id = _current
    if app_id is None or (under_way := timing.doing(app_id)) is None:
        return None
    return {"id": app_id, "step": under_way.step, "seconds": int(under_way.seconds)}


def end_a_hung_step() -> None:
    """Give up on a browser step that has run too long, and stop Chrome so the call it is stuck in returns."""
    app_id = _current
    under_way = None if app_id is None else timing.doing(app_id)
    if (under_way is None or under_way.given_up or under_way.step not in BROWSER_STEPS
            or under_way.seconds <= STEP_LIMIT):
        return
    under_way.give_up()  # before the kill, so that the freed call finds it given up
    timing.log.warning("#%s %s: the page stopped answering, stopping Chrome", app_id, under_way.step)
    _browser.kill()


def _beat(stop: threading.Event) -> None:
    while not stop.wait(HEARTBEAT):
        if (app_id := _current) is not None:
            try:
                store.heartbeat(app_id)
            except Exception:  # a missed beat only matters after two minutes; keep beating
                pass
        try:
            end_a_hung_step()
        except Exception as e:  # keep beating
            timing.log.warning("could not end a hung step: %s", type(e).__name__)


def _hold_for_recorder() -> None:
    _browser.close()
    _released.set()
    while _paused.is_set():
        time.sleep(1)


def _loop() -> None:
    global _thread
    stop_beat = threading.Event()
    threading.Thread(target=_beat, args=(stop_beat,), name="apply-heartbeat", daemon=True).start()
    try:
        store.repair_stale(STALE)
        idle_since = time.monotonic()
        while True:
            if _paused.is_set():
                _hold_for_recorder()
            ctx = context()
            try:
                did = run_once(ctx)
            except BrowserBusy:
                return
            finally:
                shutil.rmtree(ctx.folder, ignore_errors=True)
            if did:
                idle_since = time.monotonic()
                time.sleep(random.uniform(*PAUSE))
            elif time.monotonic() - idle_since > IDLE_EXIT:
                return
            else:
                time.sleep(IDLE_SLEEP)
    finally:
        stop_beat.set()
        _browser.close()
        _released.set()
        with _lock:
            _thread = None


def is_running() -> bool:
    with _lock:
        return _thread is not None and _thread.is_alive()


def kick() -> None:
    """Start the worker unless it is running (or switched off with APPLY_WORKER=0, as in the tests)."""
    global _thread
    if os.environ.get("APPLY_WORKER") == "0":
        return
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="apply-worker", daemon=True)
            _thread.start()


def look_into(app: dict, details: str) -> None:
    """Have Claude look into an application you marked as failed, without holding up the queue: it needs no browser."""
    if os.environ.get("APPLY_WORKER") == "0":
        return

    def work() -> None:
        try:
            healing.reported(app, details)
        finally:
            _looking.discard(app["id"])
    _looking.add(app["id"])
    threading.Thread(target=work, name="apply-diagnosis", daemon=True).start()


def is_looking_into(app_id: int) -> bool:
    return app_id in _looking


def release_browser(timeout: float = 30) -> bool:
    """Ask the worker to close the browser so the recorder can use the profile; False if it is still busy."""
    _released.clear()
    _paused.set()
    if not is_running():
        return True
    return _released.wait(timeout)


def resume_browser() -> None:
    _paused.clear()
    kick()
