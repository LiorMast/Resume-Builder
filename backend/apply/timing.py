"""Where an application's time goes: each step's seconds in a log file, and what each run spent them on.

    01:12:08 #43 AI draft (3 questions, claude-opus-5-5)…
    01:12:14 #43 AI draft: 5.6 s
    01:12:31 #43 done in 38.2 s: fill 17.0 · AI draft 5.6 · load page 4.1 · … · other 1.2

A step is logged as it starts too, so one that hangs shows while it does. Steps don't go inside one another: a run's
last line adds them up, and "other" is the time no step accounts for. The log says what was done and for how long, never
the questions, the answers or the text of an error (it may quote either).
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

_run: ContextVar[tuple[int, dict[str, float]] | None] = ContextVar("run", default=None)  # its id, and seconds by step
_files: set[Path] = set()  # logs being written to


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
def run(app_id: int):
    """Everything done for one application: its steps are logged under its number and added up at the end."""
    _open()
    spent: dict[str, float] = {}
    token, began = _run.set((app_id, spent)), clock()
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
    began, failed = clock(), ""
    try:
        yield
    except BaseException as e:
        failed = f", {type(e).__name__}"
        raise
    finally:
        seconds = clock() - began
        if current := _run.get():
            current[1][name] = current[1].get(name, 0.0) + seconds
        log.info("%s: %.1f s%s", name, seconds, failed)
