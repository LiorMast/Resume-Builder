"""Jobvite job pages (jobs.jobvite.com/<company>/job/<id>): the generic recipe finds the apply form and fills it, but
the CV goes in through "Select" under Add Resume, which opens a menu of sources (its File takes the CV, and sends it
up to Jobvite as soon as it is chosen)."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Frame

from backend.apply import human
from backend.apply.sites.generic import Generic

HOST = "jobs.jobvite.com"
SELECT = "button[jv-add-attachment][attachment-label=Resume]"
RESUME = {"id": "resume", "name": "resume", "label": "Resume", "kind": "file", "required": True, "options": [],
          "accept": "", "locator": "#attachmentDropdown:not(.ng-hide) input[type=file]"}  # the menu Select opened


class Jobvite(Generic):
    key = "jobvite"
    name = "Jobvite"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return (parts.hostname or "").lower() == HOST and "/job/" in parts.path

    def questions(self, frame: Frame, url: str) -> list[dict]:
        return super().questions(frame, url) + ([dict(RESUME)] if frame.locator(SELECT).count() else [])

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        """The other answers first (a click elsewhere closes the menu), then the CV through Select's menu."""
        cv = [a for a in answers if a["qid"] == RESUME["id"] and a.get("value")]
        super().fill(frame, questions, [a for a in answers if a["qid"] != RESUME["id"]], files)
        if cv:
            human.click(frame.locator(SELECT))
            super().fill(frame, questions, cv, files)
