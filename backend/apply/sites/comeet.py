"""Comeet hosted job pages (www.comeet.com/jobs/...): the form is an iframe from comeet.co, on some boards only after
"Apply for this job" is clicked."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.browser import DeadEnd
from backend.apply.sites.generic import APPLY_TEXTS, Generic

HOSTS = {"comeet.com", "www.comeet.com"}
FIRST_FIELD = "#inputFirstName"
PAGE_PARTS = {"selected_country"}  # the phone's country picker: the phone number carries its country code
FORM_WAIT_MS = 45_000  # on a slow day the form took 27 s
ID = re.compile(r"/([0-9A-F]+\.[0-9A-F]+)(?=/|$)", re.I)  # a company's or a job's, in a link: .../59.004/dev/FF.476


class Comeet(Generic):
    key = "comeet"
    name = "Comeet"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return (parts.hostname or "").lower() in HOSTS and parts.path.startswith("/jobs/")

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        company_and_job = ID.findall(urlsplit(url).path)
        if len(company_and_job) > 1 and company_and_job[-1] not in page.url:  # it led to the company's list of jobs
            raise DeadEnd("This job is no longer posted.")
        label = re.compile(APPLY_TEXTS, re.I)
        apply = page.get_by_role("button", name=label).or_(page.get_by_role("link", name=label)).filter(visible=True)
        if browser.open_with(page, apply, FIRST_FIELD, FORM_WAIT_MS):
            return browser.frame_with(page, FIRST_FIELD)
        return super().open(page, url)  # no form where expected (a new layout): look like any page

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return [q for q in browser.read_form(frame) if q["id"] not in PAGE_PARTS]
