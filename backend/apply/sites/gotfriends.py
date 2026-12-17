"""GotFriends job pages (www.gotfriends.co.il/jobslobby/...): "שלחו קורות חיים עכשיו" opens a dialog that takes only
the resume. Its consent box is ticked; its marketing box (הנני מאשר/ת קבלת דיוור) is left alone. Its reCAPTCHA is
cleared by the runner, which sees it once the dialog shows."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic

HOSTS = {"gotfriends.co.il", "www.gotfriends.co.il"}
FORM = "#CvFormGlobal"  # the dialog's form; the page's other forms reuse its field ids
OPEN_BUTTON = ".bottom button.popupHpOpen"  # the job's own button: it puts the job's id into the dialog
CONSENT = f"{FORM} #agree_checkN"
SEND = f"{FORM} #sendButton"
RESUME = {"id": "resume", "name": "resume", "label": "קורות חיים", "kind": "file", "required": True, "options": [],
          "accept": "", "locator": f"{FORM} input[name=fileCV]"}
DIALOG_WAIT_MS = 10_000


class GotFriends(Generic):
    key = "gotfriends"
    name = "GotFriends"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return (parts.hostname or "").lower() in HOSTS and parts.path.startswith("/jobslobby/")

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        if not browser.open_with(page, page.locator(OPEN_BUTTON).filter(visible=True), SEND, DIALOG_WAIT_MS):
            raise FillError("The send-CV dialog did not open.")
        return page.main_frame

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return [dict(RESUME)]

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        super().fill(frame, questions, answers, files)
        browser.tick(frame.locator(CONSENT))

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(SEND)
