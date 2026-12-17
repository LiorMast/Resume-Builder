"""Entrypoint's careers page (www.entrypoint.co.il/en/careers#<role>): every job is a card on the one page, and the
card's Apply opens a dialog for that role (name, email, phone, CV, consent to process this application). The only
other form on the page is the newsletter signup, which must never be taken for the application."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic

HOSTS = {"entrypoint.co.il", "www.entrypoint.co.il"}
PATHS = {"/careers", "/en/careers"}
DIALOG = ".ep-careers-apply-dialog"
APPLY = ".ep-careers-job-actions button.ep-mkt-pill-solid"  # beside "View details" and "Translate with AI"
DIALOG_WAIT_MS = 15_000  # the cards come from the site's API after the page loads


def role(url: str) -> str:
    """The job's role number, from the address's #<number>."""
    return urlsplit(url).fragment if urlsplit(url).fragment.isdigit() else ""


class Entrypoint(Generic):
    key = "entrypoint"
    name = "Entrypoint"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return ((parts.hostname or "").lower() in HOSTS and parts.path.rstrip("/") in PATHS) and bool(role(url))

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        number = role(url)
        card = page.locator("article.ep-careers-job").filter(has_text=re.compile(rf"Role #{number}\b"))
        apply = card.locator(APPLY).filter(visible=True)
        if not browser.open_with(page, apply, f"{DIALOG} form", DIALOG_WAIT_MS):
            raise FillError(f"Role #{number} is not on Entrypoint's careers page any more.")
        return page.main_frame

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return browser.read_form(frame, within=f"{DIALOG} form")

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(f"{DIALOG} button[type=submit]")
