"""The runner's browser, for real: a tab in the app's Chromium driven by a recipe."""
from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from backend.apply import browser, evidence, fixes, signin, sites
from backend.apply.browser import Browser
from backend.apply.sites import Recipe
from backend.apply.timing import Hung, step
from humanbrowser import captchas, vision
from tools import llm

OUTCOME_WAIT = 20   # seconds to look for a confirmation after Submit


def solve_captcha(page: Page) -> str:
    """What cleared the page's captchas, for the log ("" when they are left for you): a click on a box, or the
    picture puzzle behind it solved with the vision models set up here."""
    results = captchas.clear(page, models=vision.from_env(gemini_models=llm.gemini_models()))
    return " ".join(r.describe() for r in results) if results else ""


class PlaywrightSession:
    def __init__(self, recipe: Recipe, page: Page, url: str, watcher: evidence.Watcher | None = None):
        self.recipe, self.page, self.url = recipe, page, url
        self.watcher = watcher or evidence.Watcher(page)
        self.recipe_key = recipe.key
        self.errors: list[str] = []
        self._before = ""
        self.frame = recipe.open(page, recipe.form_url(url))
        self._opened = browser.page_text(page)

    def questions(self) -> list[dict]:
        return self.recipe.questions(self.frame, self.url)

    def fill(self, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        self.recipe.fill(self.frame, questions, answers, files)

    def next_page(self) -> bool:
        return self.recipe.next_page(self.frame)

    def screenshot(self) -> bytes:
        return browser.window_shot(self.page) if self.recipe.careful else browser.form_shot(self.page, self.frame)

    def submit(self) -> str:
        self._before = browser.page_text(self.page)
        self.recipe.submit(self.frame)
        return self.outcome()

    def outcome(self) -> str:
        """Look for the confirmation for up to 20 s; stop early when a challenge shows."""
        deadline = time.monotonic() + OUTCOME_WAIT
        while True:
            result = self.recipe.outcome(self.page, self._before)
            if result == "confirmed" or time.monotonic() > deadline or self.recipe.challenge(self.page):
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
        return self.recipe.challenge(self.page)

    def solve_captcha(self) -> str:
        return solve_captcha(self.page)

    def sign_in(self) -> str:
        with self.watcher.off_record():
            return signin.sign_in(self.page)

    def enter_code(self, code: str) -> None:
        self.recipe.enter_code(self.page, code)

    def evidence(self) -> evidence.Evidence:
        return evidence.capture(self.page, self.frame, self.watcher, careful=self.recipe.careful)

    def values(self) -> list[dict]:
        return browser.read_values(self.frame)

    def already_sent(self) -> bool:
        """Whether the page thanks you for applying in words that weren't there when the form opened. A page that can't
        be asked raises: a recipe's look skips what it can't read, which would pass for "no"."""
        sent = self.recipe.outcome(self.page, self._opened) == "confirmed"
        self.page.evaluate("1")
        return sent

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

    def open(self, recipe_key: str, url: str, *, headed: bool, fix: dict | None = None) -> PlaywrightSession:
        recipe = fixes.repaired(sites.pick_recipe(url, sites.load()["recorded"], forced=recipe_key), fix, url)
        with step("start Chrome", "shown" if headed else "hidden"):
            page = self.browser.page(headed=headed)
        watcher = evidence.Watcher(page)
        try:
            with step("load page", recipe.key):
                return PlaywrightSession(recipe, page, url, watcher)
        except browser.DeadEnd:
            page.close()
            raise
        except Hung:  # Chrome was stopped: nothing to look at. Nothing was filled in yet, so nothing was sent
            raise
        except Exception as e:
            def look() -> evidence.Evidence:
                frame = page.main_frame if recipe.careful else browser.best_frame(page)  # finding the best marks it
                return evidence.capture(page, frame, watcher, careful=recipe.careful)
            try:
                seen = evidence.for_the_record(look, evidence.Evidence())
            except Hung as hung:
                raise Hung(f"{hung} {e}") from e
            page.close()
            raise evidence.OpenFailed(str(e) or type(e).__name__, seen) from e
