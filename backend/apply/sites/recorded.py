"""A macro you recorded with Playwright's recorder, for the site its pattern names."""
from __future__ import annotations

import re
from fnmatch import fnmatchcase

from backend.apply.sites.recipe import Recipe


def _bare(url: str) -> str:
    """The URL without its scheme, case-folded, so a pattern works with or without https://."""
    return re.sub(r"^[a-z][a-z0-9+.-]*://", "", url.strip(), flags=re.I).casefold()


class Recorded(Recipe):
    def __init__(self, entry: dict):
        self.entry = entry
        self.key = entry["key"]
        self.name = entry["name"]

    def matches(self, url: str) -> bool:
        return fnmatchcase(_bare(url), _bare(self.entry["pattern"]))
