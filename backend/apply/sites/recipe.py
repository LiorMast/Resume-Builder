"""The base of every recipe: how to apply on one kind of site."""
from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.browser import FillError, NotSent
from humanbrowser import human


ENABLE_WAIT_MS = 3000


class Recipe:
    """Subclasses set key and name and override what their site does differently."""

    key = ""
    name = ""
    reads_form = True  # questions come from the page, so none means there is no form

    def matches(self, url: str) -> bool:
        return False

    def form_url(self, url: str) -> str:
        return url

    def open(self, page: Page, url: str) -> Frame:
        """Go to the form and return the frame holding it."""
        raise NotImplementedError

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return browser.read_form(frame)

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        by_id = {q["id"]: q for q in questions}
        for answer in answers:
            if answer["qid"] in by_id:
                browser.fill_answer(frame, by_id[answer["qid"]], answer, files)

    def next_page(self, frame: Frame) -> bool:
        """Go on to the form's next page; False when this is its last page (a one-page form's only one)."""
        return False

    def submit_button(self, frame: Frame) -> Locator:
        raise NotImplementedError

    def submit(self, frame: Frame) -> None:
        button = self.submit_button(frame)
        if not button.count():
            raise NotSent("No submit button was found on the form.")
        for _ in range(ENABLE_WAIT_MS // 500):  # a form may enable it a moment after its last answer
            if button.first.is_enabled():
                break
            frame.page.wait_for_timeout(500)
        else:
            raise NotSent("Submit stays greyed out: the form still misses something (see the screenshot).")
        human.click(button)

    def outcome(self, page: Page, before: str = "") -> str:
        """"confirmed", "error" or "" (nothing seen yet); `before` is the page text from just before Submit."""
        raise NotImplementedError

    def enter_code(self, page: Page, code: str) -> None:
        found = browser.code_input(page)
        if found is None:
            raise FillError("The verification code box is no longer on the page.")
        frame, box = found
        box.fill(code)
        try:
            self.submit(frame)
        except FillError:
            box.press("Enter")
