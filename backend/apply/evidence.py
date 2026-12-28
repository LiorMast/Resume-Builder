"""What a failed run left behind: how the page looked, what it held, and what it and the network said.

A Watcher listens from the moment the tab opens; `capture` reads the page once the run has failed. Never kept: cookies,
request headers, and anything from a password box.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page, Request

from backend.apply import browser
from backend.apply.recorder import PASSWORD
from backend.apply.timing import Hung, step

LINES = 300          # console lines and requests kept
LINE_CHARS = 1_000
BODY_CHARS = 20_000
FRAMES = 8           # frames whose page is kept
SECRET = "[left out: it holds a password]"


@dataclass
class Evidence:
    url: str = ""
    title: str = ""
    chrome: str = ""                                            # the browser's version
    form_shot: bytes | None = None                              # the whole form, scrolled parts included
    window_shot: bytes | None = None                            # what the window showed
    html: dict[str, str] = field(default_factory=dict)          # by frame: "form", "page", "frame-2"…
    values: list[dict] = field(default_factory=list)            # what the form held (browser.read_values)
    errors: list[str] = field(default_factory=list)             # what the form said was wrong
    console: list[str] = field(default_factory=list)
    network: list[dict] = field(default_factory=list)           # what was sent, and the requests that failed


class OpenFailed(Exception):
    """A recipe could not get to its form. The tab is closed by the time this is raised: it carries what it showed."""

    def __init__(self, message: str, evidence: Evidence):
        super().__init__(message)
        self.evidence = evidence


def _or(default, read, *args):
    """What `read` gives, or the default when the page can't say any more: a report takes what there is."""
    try:
        return read(*args)
    except (PlaywrightError, UnicodeDecodeError):
        return default


def for_the_record(ask, default=None):
    """What `ask` gets from the page for a report, as a step of its own so that a hang is ended; the default when the
    page can't say. A hang is raised (Hung): it says more about what went wrong than the page would have."""
    try:
        with step("picture"):
            return ask()
    except Hung:
        raise
    except Exception:
        return default


def _safe(body: str | None) -> str:
    text = body or ""
    return SECRET if PASSWORD.search(text.casefold()) else text[:BODY_CHARS]


class Watcher:
    """Listens to a tab from now on: its console and errors, what it sends, and the requests that fail."""

    def __init__(self, page: Page):
        self.console: list[str] = []
        self._requests: list[Request] = []
        self._done: set[Request] = set()   # answered whole: only their replies can be read without waiting
        page.on("console", lambda m: self._say(f"{m.type}: {m.text}"))
        page.on("pageerror", lambda e: self._say(f"page error: {e}"))
        page.on("requestfailed", lambda r: self._requests.append(r) if r.method == "GET" else None)
        page.on("request", lambda r: self._requests.append(r) if r.method != "GET" else None)
        page.on("requestfinished", self._finished)

    def _say(self, line: str) -> None:
        self.console = [*self.console, line[:LINE_CHARS]][-LINES:]

    @contextmanager
    def off_record(self):
        """Forget what is sent meanwhile: signing in sends a password."""
        kept = len(self._requests)
        try:
            yield
        finally:
            del self._requests[kept:]

    def _finished(self, request: Request) -> None:
        self._done.add(request)

    def network(self) -> list[dict]:
        return [self._entry(r) for r in self._requests[-LINES:]]

    def _entry(self, request: Request) -> dict:
        response = _or(None, lambda: request.response()) if request in self._done else None
        status = response.status if response else None
        reply = _or("", lambda: response.text()) if status and status >= 400 else ""
        return {"method": request.method, "url": request.url, "status": status, "failed": request.failure or "",
                "sent": _safe(_or("", lambda: request.post_data)), "reply": _safe(reply)}


def _frames(page: Page, form: Frame) -> dict[str, str]:
    out = {}
    for i, frame in enumerate(page.frames[:FRAMES]):
        name = "form" if frame == form else "page" if frame == page.main_frame else f"frame-{i}"
        if html := _or("", browser.page_html, frame):
            out[name] = html
    return out


def capture(page: Page, form: Frame, watcher: Watcher, *, careful: bool = False) -> Evidence:
    """Everything the page can still say. A page that is gone gives only what the watcher heard. A `careful` recipe's
    page isn't resized for a picture of the whole form: the page would notice."""
    return Evidence(
        url=page.url, title=_or("", page.title), chrome=_or("", lambda: page.context.browser.version),
        form_shot=_or(None, browser.window_shot, page) if careful else _or(None, browser.form_shot, page, form),
        window_shot=_or(None, browser.window_shot, page),
        html=_frames(page, form), values=_or([], browser.read_values, form), errors=_or([], browser.form_errors, form),
        console=list(watcher.console), network=watcher.network())
