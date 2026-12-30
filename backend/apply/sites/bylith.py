"""Bylith's job pages (www.bylith.com/careers/position/14). The form marks nothing as required, its phone takes digits
only, and the page thanks you for any answer its server gives, a refusal included: only an answer that took the
application counts."""
from __future__ import annotations

import re

from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.sites.job_form import JobForm

NEEDED = {"full_name", "e_mail", "phone_number", "bylith-input-file"}


class Bylith(JobForm):
    key = "bylith"
    name = "Bylith"
    jobs = re.compile(r"bylith\.com/careers/position/\d+/?\?")
    form = "form:has([name=bylith-input-file])"
    local_phone = "phone_number"
    sent_to = "/careers/apply"

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return [{**q, "required": q["id"] in NEEDED} for q in super().questions(frame, url)]

    def outcome(self, page: Page, before: str = "") -> str:
        reply = browser.reply_status(page.main_frame, self.sent_to)
        return "confirmed" if reply is not None and 200 <= reply < 300 else super().outcome(page, before)
