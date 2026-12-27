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
from humanbrowser import human

HOSTS = {"gotfriends.co.il", "www.gotfriends.co.il"}
FORM = "#CvFormGlobal"  # the dialog's form; the page's other forms reuse its field ids
OPEN_BUTTON = ".bottom button.popupHpOpen"  # the job's own button: it puts the job's id into the dialog
CONSENT = f"{FORM} #agree_checkN"
SEND = f"{FORM} #sendButton"
# the cookie notice covers the dialog's Send, and closing it while the dialog is open closes the dialog too
REJECT_COOKIES = "#rejectAll"
SENT_PATH = "/thanksforcv"  # the page after sending: it thanks you in a picture, so its address is what tells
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
        cookies = page.locator(REJECT_COOKIES).filter(visible=True)
        if cookies.count():
            human.click(cookies.first)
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

    def outcome(self, page: Page, before: str = "") -> str:
        return "confirmed" if urlsplit(page.url).path.startswith(SENT_PATH) else super().outcome(page, before)
