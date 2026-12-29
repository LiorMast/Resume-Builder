"""Entrypoint's careers page (www.entrypoint.co.il/en/careers#<role>): every job is a card on the one page, and the
card's Apply opens a dialog for that role (name, email, phone, CV, consent to process this application). The only
other form on the page is the newsletter signup, which must never be taken for the application.

The phone's country code is a button beside it, and a number typed with the code is refused. A form that was refused
says so in a status line; one that was taken just closes its dialog, with no thank-you."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.answers import national_number
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic

HOSTS = {"entrypoint.co.il", "www.entrypoint.co.il"}
PATHS = {"/careers", "/en/careers"}
DIALOG = ".ep-careers-apply-dialog"
APPLY = ".ep-careers-job-actions button.ep-mkt-pill-solid"  # beside "View details" and "Translate with AI"
PHONE = "career-phone"
COUNTRY = f"{DIALOG} .phone-input-country-button"  # its text is the code alone: +972
STATUS = f"{DIALOG} .ep-careers-form-status"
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

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        country = frame.locator(COUNTRY)
        code = f"({country.inner_text().strip()})" if country.count() else ""
        super().fill(frame, questions, [dict(a, value=national_number(a["value"], code))
                                        if a["qid"] == PHONE and a["value"] else a for a in answers], files)

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(f"{DIALOG} button[type=submit]")

    def errors(self, frame: Frame) -> list[str]:
        said = [text.strip() for text in frame.locator(STATUS).all_inner_texts()]
        return super().errors(frame) + [text for text in said if text]

    def outcome(self, page: Page, before: str = "") -> str:
        if self.matches(page.url) and not page.locator(DIALOG).count():
            return "confirmed"
        return super().outcome(page, before)
