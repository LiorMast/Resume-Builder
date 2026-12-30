"""IBI's job pages (www.ibi.co.il/career/...), whose form is made with Contact Form 7. Its phone box keeps 10 characters
and drops the rest, so it is given the number as dialled in Israel."""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from playwright.sync_api import Frame, Page

from backend.apply.sites.job_form import JobForm

PRIVACY = "Privacy_Policy_Approval__c"  # ticked by the site, and needed, though it isn't marked so
THANKS_PATHS = {"/תודה/", "/thankyou/"}
NOT_SENT = ".wpcf7-form:is(.failed, .spam, .aborted) .wpcf7-response-output"


class IBI(JobForm):
    key = "ibi"
    name = "IBI"
    jobs = re.compile(r"ibi\.co\.il/career/[^/?]+/?\?")
    form = "form.wpcf7-form:has([name=cv-file])"
    local_phone = "phone"
    sent_to = "/feedback"

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return [{**q, "required": q["required"] or q["id"] == PRIVACY} for q in super().questions(frame, url)]

    def outcome(self, page: Page, before: str = "") -> str:
        if unquote(urlsplit(page.url).path) in THANKS_PATHS:
            return "confirmed"
        return super().outcome(page, before)

    def errors(self, frame: Frame) -> list[str]:
        return super().errors(frame) + [text.strip() for text in frame.locator(NOT_SENT).all_inner_texts()]
