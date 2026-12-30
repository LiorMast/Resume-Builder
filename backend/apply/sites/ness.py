"""Ness job pages (www.ness-tech.co.il/careers/job/43925): a short form beside the job (a name, an email and the CV), which
the site mails to its recruiters. It goes to its thank-you page on almost any reply to that, a refusal included, so a CV
counts as sent only once the site's server took it."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.browser import DeadEnd, FillError
from backend.apply.sites.generic import Generic

HOSTS = {"ness-tech.co.il", "www.ness-tech.co.il"}
JOB_PATH = re.compile(r"/careers/job/(\d+)/?")
THANKS_PATH = "/careers/thank-you"
FORM = "#contactFrom"
SAID = f"{FORM} .mainAcctErrorAlert, {FORM} .error-message"  # under a box; in place of the form when Ness takes no CVs
# the status its server answered the CV with, 0 for no answer
REPLY_JS = """() => performance.getEntriesByType("resource")
  .filter((e) => e.name.endsWith("/api/Email/send-email")).at(-1)?.responseStatus ?? 0"""
JOB_WAIT_MS = 15_000


def job_id(url: str) -> str:
    """The job's number in a job page's address, "" for any other page."""
    parts = urlsplit(url)
    path = JOB_PATH.fullmatch(parts.path)
    return path.group(1) if path and (parts.hostname or "").lower() in HOSTS else ""


class Ness(Generic):
    key = "ness"
    name = "Ness"

    def matches(self, url: str) -> bool:
        return bool(job_id(url))

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        job = page.locator("#desc li", has_text=job_id(url))
        for _ in range(JOB_WAIT_MS // 250):
            if not job_id(page.url):  # led on to the list of jobs
                raise DeadEnd("This job is no longer posted.")
            if job.count():  # the form shows before the job does, but sent then, its mail would not name the job
                return page.main_frame
            page.wait_for_timeout(250)
        raise FillError("Ness's job page did not load.")

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """The form's boxes: it needs them all, though it marks none, and its one upload is the CV."""
        return [{**q, "required": True, "name": "resume" if q["kind"] == "file" else q["name"]}
                for q in browser.read_form(frame, within=FORM)]

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(f"{FORM} button[type=submit]")

    def outcome(self, page: Page, before: str = "") -> str:
        if urlsplit(page.url).path != THANKS_PATH:
            return super().outcome(page, before)
        return "confirmed" if self._taken(page.main_frame) else ""

    def errors(self, frame: Frame) -> list[str]:
        if urlsplit(frame.url).path == THANKS_PATH and not self._taken(frame):
            status = frame.evaluate(REPLY_JS)
            return [f"Ness's site thanked you, but its server {f'answered {status}' if status else 'did not answer'}: "
                    "your CV may not have arrived."]
        said = [text.strip() for text in frame.locator(SAID).filter(visible=True).all_inner_texts()]
        return super().errors(frame) + [text for text in said if text]

    @staticmethod
    def _taken(frame: Frame) -> bool:
        return 200 <= frame.evaluate(REPLY_JS) < 300
