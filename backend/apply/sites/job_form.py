"""The base of sites that keep the application form on the job's own page, for anyone to send: the page holds one form
that takes a CV, a closed job has none, and the site's server says what became of a send."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.answers import israeli_number
from backend.apply.browser import DeadEnd, FillError
from backend.apply.sites.generic import Generic, settle

FORM_WAIT_MS = 15_000


class JobForm(Generic):
    """Subclasses set key, name and what is below, and override what their site does differently."""

    jobs = re.compile("")  # a job page's address, from its host (without www) on
    form = ""              # the application form
    gone = ""              # what shows in its place once the job is closed, where the site doesn't answer "not found"
    local_phone = ""       # the phone's question, where only a number as dialled in Israel is taken
    sent_to = ""           # the end of the address the form is sent to, for what the server answered there

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        address = f"{(parts.hostname or '').lower().removeprefix('www.')}{parts.path}?{parts.query}"
        return bool(self.jobs.match(address))

    def open(self, page: Page, url: str) -> Frame:
        answer = page.goto(url, wait_until="domcontentloaded")
        for _ in range(FORM_WAIT_MS // 250):
            if (answer and answer.status == 404) or (self.gone and page.locator(self.gone).count()):
                raise DeadEnd("This job is no longer posted.")
            if page.locator(self.form).count():
                if self.sent_to:  # the browser forgets what a page asks for after its first 250 requests
                    page.evaluate("performance.setResourceTimingBufferSize(5000)")
                settle(page)  # its script may take over the form only once the page has loaded
                return page.main_frame
            page.wait_for_timeout(250)
        raise FillError(f"{self.name}'s application form did not load.")

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """The form's own fields; its one upload is the CV."""
        return [{**q, "name": "resume"} if q["kind"] == "file" else q
                for q in browser.read_form(frame, within=self.form)]

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        super().fill(frame, questions, [{**a, "value": israeli_number(a["value"])}
                                        if a["qid"] == self.local_phone and a["value"] else a for a in answers], files)

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(self.form).locator("[type=submit], button:not([type])").filter(visible=True)

    def _refused(self, frame: Frame) -> bool:
        """Whether the form was sent, and the server did not take it or gave no answer."""
        reply = browser.reply_status(frame, self.sent_to) if self.sent_to else None
        return reply is not None and not 200 <= reply < 300

    def outcome(self, page: Page, before: str = "") -> str:
        if self._refused(page.main_frame):
            return ""  # it may have arrived all the same: for you to check, with the reason (`errors`)
        return super().outcome(page, before)

    def errors(self, frame: Frame) -> list[str]:
        said = super().errors(frame)
        if self._refused(frame):
            reply = browser.reply_status(frame, self.sent_to)
            said.append(f"{self.name}'s server {f'answered {reply}' if reply else 'did not answer'}: "
                        "your application may not have arrived.")
        return said
