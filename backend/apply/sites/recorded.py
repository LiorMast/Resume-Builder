"""A macro you recorded with Playwright's recorder, for the site its pattern names: its steps are replayed up to the
submit step to fill the form, and the rest to send it."""
from __future__ import annotations

import re
from fnmatch import fnmatchcase
from pathlib import Path

from playwright.sync_api import Frame, Page

from backend.apply import bank, recorder
from backend.apply.sites.generic import Generic, settle
from backend.apply.sites.recipe import Recipe

_GENERIC = Generic()


def _bare(url: str) -> str:
    """The URL without its scheme, case-folded, so a pattern works with or without https://."""
    return re.sub(r"^[a-z][a-z0-9+.-]*://", "", url.strip(), flags=re.I).casefold()


class Recorded(Recipe):
    reads_form = False  # a macro that only clicks asks nothing

    def __init__(self, entry: dict):
        self.entry = entry
        self.key = entry["key"]
        self.name = entry["name"]
        self.steps: list[dict] = entry.get("steps", [])
        self.submit_step: int = entry.get("submit_step", len(self.steps))
        # The recording starts at the job it was made on; `open` goes to this job's form instead.
        self.start = 1 if self.steps and self.steps[0]["action"] == "goto" else 0
        self._page: Page | None = None
        self._values: dict = {}
        self._files: dict[str, Path] = {}

    def matches(self, url: str) -> bool:
        return fnmatchcase(_bare(url), _bare(self.entry["pattern"]))

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        settle(page)
        self._page = page
        return page.main_frame

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """One required question per bank field the steps use, labelled as in the bank."""
        fields = {f["key"]: f for f in bank.load()}
        out: list[dict] = []
        for step in self.steps:
            for key in recorder.PLACEHOLDER.findall(step["value"]):
                if any(q["id"] == key for q in out):
                    continue
                field = fields.get(key, {})
                out.append({"id": key, "label": field.get("label", key), "kind": "file" if key == "resume" else
                            field.get("kind", "text"), "required": True, "options": [], "name": key, "accept": "",
                            "locator": ""})
        return out

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        self._values = {a["qid"]: a["value"] for a in answers}
        self._files = files
        self._page = recorder.run_steps(self._page or frame.page, self.steps, self._values, files, start=self.start,
                                        stop=self.submit_step)

    def submit(self, frame: Frame) -> None:
        self._page = recorder.run_steps(self._page or frame.page, self.steps, self._values, self._files,
                                        start=self.submit_step)

    def outcome(self, page: Page, before: str = "") -> str:
        return _GENERIC.outcome(self._page or page, before)

    def enter_code(self, page: Page, code: str) -> None:
        _GENERIC.enter_code(self._page or page, code)
