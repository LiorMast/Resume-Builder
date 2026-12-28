"""Where an application's time goes: each step's seconds in a log file, and what each run spent them on.

    01:12:08 #43 AI draft (3 questions, claude-opus-5-5)…
    01:12:14 #43 AI draft: 5.6 s
    01:12:31 #43 done in 38.2 s: fill 17.0 · AI draft 5.6 · load page 4.1 · … · other 1.2

A step is logged as it starts too, so one that hangs shows while it does. Steps don't go inside one another: a run's
last line adds them up, and "other" is the time no step accounts for. The log says what was done and for how long, never
the questions, the answers or the text of an error (it may quote either).

The step an application is in can be asked for (`doing`), from any thread: the web page shows it, and the worker gives
up on one that hangs, which then ends as `Hung`.
"""
from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

FILE = "apply.log"
MAX_BYTES, OLD_FILES = 1_000_000, 2
LOGGERS = ("backend.apply", "tools.llm")  # what the file holds: the steps, and the AI requests that failed
log = logging.getLogger("backend.apply")
clock = time.monotonic

# the run's id, its seconds by step, and whether its step under way is the application's
_run: ContextVar[tuple[int, dict[str, float], bool] | None] = ContextVar("run", default=None)
_files: set[Path] = set()  # logs being written to
# by application id; no lock: every access is one get, set or pop of one key, each atomic in Python
_doing: dict[int, Doing] = {}


class Hung(Exception):
    """The step was given up on: its page stopped answering."""


class Doing:
    """A step under way."""

    def __init__(self, step: str):
        self.step, self.began, self.given_up = step, clock(), False

    @property
    def seconds(self) -> float:
        return clock() - self.began

    def give_up(self) -> None:
        """Have the step end as Hung, however the call it is stuck in ends."""
        self.given_up = True


def doing(app_id: int | None = None) -> Doing | None:
    """The step this application is in (by default the current run's), None between steps."""
    if app_id is None and (current := _run.get()):
        app_id = current[0]
    return _doing.get(app_id)


def home() -> Path:
    """The log's folder (APPLY_LOG_DIR, else ~/.local/share/resume-builder/logs), private to you."""
    folder = Path(os.environ.get("APPLY_LOG_DIR") or Path.home() / ".local/share/resume-builder/logs")
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    return folder


def _tag(record: logging.LogRecord) -> bool:
    """Say which application a line is about, whoever logs it."""
    current = _run.get()
    record.run = f"#{current[0]} " if current else ""
    return True


def _open() -> None:
    """Log to the file from now on. One that can't be written never stops an application."""
    try:
        path = home() / FILE
        if path in _files:
            return
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=OLD_FILES, encoding="utf-8")
    except OSError as e:
        log.warning("No apply log: %s", e)
        return
    handler.addFilter(_tag)
    handler.setFormatter(logging.Formatter("%(asctime)s %(run)s%(message)s", "%Y-%m-%d %H:%M:%S"))
    for name in LOGGERS:
        logging.getLogger(name).addHandler(handler)
        logging.getLogger(name).setLevel(logging.INFO)
    _files.add(path)


@contextmanager
def run(app_id: int, *, watched: bool = True):
    """Everything done for one application: its steps are logged under its number and added up at the end. One that is
    not `watched` (a diagnosis in a thread of its own) doesn't show as the application's step under way."""
    _open()
    spent: dict[str, float] = {}
    token, began = _run.set((app_id, spent, watched)), clock()
    try:
        yield
    finally:
        total = clock() - began
        parts = [*sorted(spent.items(), key=lambda kv: -kv[1]), ("other", total - sum(spent.values()))]
        log.info("done in %.1f s: %s", total, " · ".join(f"{name} {seconds:.1f}" for name, seconds in parts))
        _run.reset(token)


@contextmanager
def step(name: str, detail: str = ""):
    """One thing an application waits on."""
    log.info("%s%s…", name, f" ({detail})" if detail else "")
    current, under_way, failed = _run.get(), Doing(name), ""
    watched = current is not None and current[2]
    if watched:
        _doing[current[0]] = under_way
    try:
        yield
    except BaseException as e:
        failed = f", {type(e).__name__}"
        raise
    finally:
        seconds = under_way.seconds
        if current:
            current[1][name] = current[1].get(name, 0.0) + seconds
        if watched:
            _doing.pop(current[0], None)
        log.info("%s: %.1f s%s", name, seconds, failed)
        if under_way.given_up:
            raise Hung(f"The page stopped answering ({name}).")
