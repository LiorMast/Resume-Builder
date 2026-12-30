"""Elbit's job pages (elbitsystemscareer.com/job/?jid=20414): a name, a phone, an email, the CV, and a privacy box that
Submit waits for. What became of a send shows for 6 seconds in an alert, and the form is emptied either way."""
from __future__ import annotations

import re

from playwright.sync_api import Frame, Page

from backend.apply.browser import element
from backend.apply.sites.job_form import JobForm

SENT = ".MuiAlert-colorSuccess"
# the boxes' ids are made by React and can change from one visit to the next: each goes by the type of its input
FIELDS = {"text": "name", "tel": "phone", "email": "email", "file": "resume", "checkbox": "privacy"}


class Elbit(JobForm):
    key = "elbit"
    name = "Elbit"
    jobs = re.compile(r"elbitsystemscareer\.com/job/?\?(.*&)?jid=\d+")
    form = "form:has(#resume-input)"
    gone = 'text="Job not found"'
    sent_to = "/actions-elbit"

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """The form needs them all, though it doesn't mark the privacy box."""
        read = super().questions(frame, url)
        named = [FIELDS[element(frame.locator(q["locator"]).first)["type"]] for q in read]
        return [{**q, "id": name, "name": name, "required": True} for q, name in zip(read, named)]

    def outcome(self, page: Page, before: str = "") -> str:
        return "confirmed" if page.locator(SENT).count() else super().outcome(page, before)
