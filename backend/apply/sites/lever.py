"""Lever job boards (jobs.lever.co): the form is the posting's /apply page, one block (li.application-question) per
question. The location is chosen from Lever's own suggestions: choosing one is what fills its hidden selectedLocation."""
from __future__ import annotations

import random
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic

HOSTS = {"jobs.lever.co", "jobs.eu.lever.co"}
BLOCK = "li.application-question"
SUGGESTION = ".dropdown-location"
FORM_WAIT_MS = 20_000
SUGGESTION_WAIT_MS = 5_000
READ_RESUME = ".resume-upload-success, .resume-upload-failure, .resume-upload-oversize"  # Lever's verdicts
READ_WAIT_MS = 30_000


class Lever(Generic):
    key = "lever"
    name = "Lever"

    def matches(self, url: str) -> bool:
        return (urlsplit(url).hostname or "").lower() in HOSTS

    def form_url(self, url: str) -> str:
        """A posting's address with its form: /<company>/<id> → /<company>/<id>/apply."""
        parts = urlsplit(url)
        path = parts.path.rstrip("/")
        if len(path.strip("/").split("/")) == 2:
            path += "/apply"
        return urlunsplit(parts._replace(path=path))

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        for _ in range(FORM_WAIT_MS // 500):
            if frame := browser.frame_with(page, BLOCK):
                return frame
            page.wait_for_timeout(500)
        return super().open(page, url)  # no form where expected (a closed job, a new layout): look like any page

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return browser.read_blocks(frame, block=BLOCK, title=".application-label", required=".required")

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        """Files first: Lever reads an uploaded resume and fills fields from it, so the answers go in after that."""
        places = {q["id"]: q for q in questions if q["name"] == "location"}
        files_first = {q["id"] for q in questions if q["kind"] == "file"}
        uploads = [a for a in answers if a["qid"] in files_first]
        super().fill(frame, questions, uploads, files)
        if any(a.get("value") for a in uploads):
            try:
                frame.locator(READ_RESUME).filter(visible=True).first.wait_for(state="visible", timeout=READ_WAIT_MS)
            except PlaywrightError:
                pass  # no verdict shown: carry on; the review screenshot shows the result
        rest = [a for a in answers if a["qid"] not in files_first and a["qid"] not in places]
        super().fill(frame, questions, rest, files)
        for answer in answers:
            if answer["qid"] in places and answer.get("source") != "blank" and answer.get("value"):
                _choose_place(frame, places[answer["qid"]], str(answer["value"]))

    def outcome(self, page: Page, before: str = "") -> str:
        if urlsplit(page.url).path.rstrip("/").endswith("/thanks"):
            return "confirmed"
        return super().outcome(page, before)


def _choose_place(frame: Frame, question: dict, value: str) -> None:
    """Type the place and click Lever's suggestion that starts with it ("Netanya" → "Netanya, ISR")."""
    box = frame.locator(question["locator"]).first
    box.fill("")
    box.press_sequentially(value, delay=random.uniform(20, 60))
    suggestions = frame.locator(SUGGESTION).filter(visible=True)
    try:
        suggestions.first.wait_for(state="visible", timeout=SUGGESTION_WAIT_MS)
    except PlaywrightError:
        raise FillError(f"No place “{value}” for “{question['label']}”") from None
    texts = [t.strip() for t in suggestions.all_inner_texts()]
    choice = browser.starting_with(value, texts)
    if choice is None:
        raise FillError(f"No place “{value}” for “{question['label']}”")
    suggestions.nth(texts.index(choice)).click()
