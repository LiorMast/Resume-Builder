"""The runner's browser, for real: a tab in the app's Chromium driven by a recipe."""
from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from backend.apply import browser, sites
from backend.apply.browser import Browser
from backend.apply.sites import Recipe
from backend.apply.timing import step
from humanbrowser import captchas, vision
from tools import llm

OUTCOME_WAIT = 20   # seconds to look for a confirmation after Submit


def solve_captcha(page: Page) -> str:
    """What cleared the page's captchas, for the log ("" when they are left for you): a click on a box, or the
    picture puzzle behind it solved with the vision models set up here."""
    results = captchas.clear(page, models=vision.from_env(gemini_models=llm.gemini_models()))
    return " ".join(r.describe() for r in results) if results else ""


class PlaywrightSession:
    def __init__(self, recipe: Recipe, page: Page, url: str):
        self.recipe, self.page, self.url = recipe, page, url
        self.recipe_key = recipe.key
        self.errors: list[str] = []
        self._before = ""
        self.frame = recipe.open(page, recipe.form_url(url))

    def questions(self) -> list[dict]:
        return self.recipe.questions(self.frame, self.url)

    def fill(self, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        self.recipe.fill(self.frame, questions, answers, files)

    def next_page(self) -> bool:
        return self.recipe.next_page(self.frame)

    def screenshot(self) -> bytes:
        return browser.form_shot(self.page, self.frame)

    def submit(self) -> str:
        self._before = browser.page_text(self.page)
        self.recipe.submit(self.frame)
        return self.outcome()

    def outcome(self) -> str:
        """Look for the confirmation for up to 20 s; stop early when a challenge shows."""
        deadline = time.monotonic() + OUTCOME_WAIT
        while True:
            result = self.recipe.outcome(self.page, self._before)
            if result == "confirmed" or time.monotonic() > deadline or browser.detect_challenge(self.page):
                break
            self.page.wait_for_timeout(1000)
        self.errors = [] if result == "confirmed" else self._form_errors()
        return result

    def _form_errors(self) -> list[str]:
        errors = []
        for frame in self.page.frames:
            try:
                errors += [e for e in browser.form_errors(frame) if e not in errors]
            except PlaywrightError:
                continue
        return errors

    def challenge(self) -> str:
        return browser.detect_challenge(self.page)

    def solve_captcha(self) -> str:
        return solve_captcha(self.page)

    def enter_code(self, code: str) -> None:
        self.recipe.enter_code(self.page, code)

    def close(self) -> None:
        try:
            self.page.close()
        except PlaywrightError:
            pass


class PlaywrightDriver:
    def __init__(self, shared: Browser):
        self.browser = shared

    @property
    def no_window(self) -> bool:
        return self.browser.no_window

    def open(self, recipe_key: str, url: str, *, headed: bool) -> PlaywrightSession:
        recipe = sites.pick_recipe(url, sites.load()["recorded"], forced=recipe_key)
        with step("start Chrome", "shown" if headed else "hidden"):
            page = self.browser.page(headed=headed)
        try:
            with step("load page", recipe.key):
                return PlaywrightSession(recipe, page, url)
        except Exception:
            page.close()
            raise
