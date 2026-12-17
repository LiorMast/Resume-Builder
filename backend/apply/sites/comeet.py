"""Comeet hosted job pages (www.comeet.com/jobs/...): the form is an iframe from comeet.co, on some boards only after
"Apply for this job" is clicked."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.sites.generic import APPLY_TEXTS, Generic
from humanbrowser import human

HOSTS = {"comeet.com", "www.comeet.com"}
FIRST_FIELD = "#inputFirstName"
PAGE_PARTS = {"selected_country"}  # the phone's country picker: the phone number carries its country code
FORM_WAIT_MS = 20_000


class Comeet(Generic):
    key = "comeet"
    name = "Comeet"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return (parts.hostname or "").lower() in HOSTS and parts.path.startswith("/jobs/")

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        label = re.compile(APPLY_TEXTS, re.I)
        apply = page.get_by_role("button", name=label).or_(page.get_by_role("link", name=label)).filter(visible=True)
        clicked = False
        for _ in range(FORM_WAIT_MS // 500):
            if frame := browser.frame_with(page, FIRST_FIELD):
                return frame
            if not clicked and apply.count():
                human.click(apply.first)
                clicked = True
            page.wait_for_timeout(500)
        return super().open(page, url)  # no form where expected (a closed job, a new layout): look like any page

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return [q for q in browser.read_form(frame) if q["id"] not in PAGE_PARTS]
