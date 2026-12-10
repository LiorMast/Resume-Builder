"""Ashby job boards (jobs.ashbyhq.com): the form is the posting's Application tab. Each question sits in an element
carrying its field name (data-field-path) and a title; Yes/No questions are two buttons there, not form controls."""
from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.model import normalize
from backend.apply.sites.generic import Generic

HOSTS = {"jobs.ashbyhq.com"}
ENTRY = "[data-field-path]"
FORM_WAIT_MS = 20_000
FIRST_NAME_LABELS = {"first name", "שם פרטי"}  # some boards ask the full-name field for the first name only


class Ashby(Generic):
    key = "ashby"
    name = "Ashby"

    def matches(self, url: str) -> bool:
        return (urlsplit(url).hostname or "").lower() in HOSTS

    def form_url(self, url: str) -> str:
        """A posting's address with its Application tab: /<board>/<id> → /<board>/<id>/application."""
        parts = urlsplit(url)
        path = parts.path.rstrip("/")
        if len(path.strip("/").split("/")) == 2:
            path += "/application"
        return urlunsplit(parts._replace(path=path))

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        for _ in range(FORM_WAIT_MS // 500):
            if frame := browser.frame_with(page, ENTRY):
                return frame
            page.wait_for_timeout(500)
        return super().open(page, url)  # no form where expected (a closed job, a new layout): look like any page

    def questions(self, frame: Frame, url: str) -> list[dict]:
        questions = browser.read_blocks(frame, block=ENTRY, title=".ashby-application-form-question-title",
                                        required="[class*=_required_]", key="data-field-path",
                                        buttons=".ashby-application-form-input-yesno")
        return [{**q, "name": "first_name"} if q["name"] == "_systemfield_name"
                and normalize(q["label"]) in FIRST_NAME_LABELS else q for q in questions]
