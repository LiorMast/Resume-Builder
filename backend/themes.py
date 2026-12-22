"""Resume themes. A theme is a folder in themes/ with theme.json (its name and structure) and theme.css (its look);
themes/README.md says how to add one. They are read on every call, so an edited theme shows on the next page load."""
from __future__ import annotations

import json
from pathlib import Path

from tools.generate import H_EDUCATION, H_EXPERIENCE, H_MILITARY, H_PROJECTS, H_SKILLS

FOLDER = Path(__file__).resolve().parent.parent / "themes"
DEFAULT = "classic"
SECTIONS = (H_EXPERIENCE, H_PROJECTS, H_EDUCATION, H_MILITARY, H_SKILLS)  # what `first` and `side` may name
CONTACT = "CONTACT"  # `side` may name this too: the contact details, otherwise under the name


def theme_ids() -> list[str]:
    """Every theme's folder name, the default first, then A to Z."""
    return sorted((p.parent.name for p in FOLDER.glob("*/theme.json")), key=lambda i: (i != DEFAULT, i))


def _load(theme_id: str) -> dict:
    folder = FOLDER / theme_id
    return {"id": theme_id, "description": "", "margins": {"x": 0.7, "y": 0.6}, "first": [], "side": [],
            **json.loads((folder / "theme.json").read_text("utf-8")),
            "css": (folder / "theme.css").read_text("utf-8")}


def all_themes() -> list[dict]:
    return [_load(i) for i in theme_ids()]


def get_theme(theme_id: str | None) -> dict:
    """The theme, or the default when there is none by that name (its folder may be gone since a resume was saved)."""
    return _load(theme_id if theme_id in theme_ids() else DEFAULT)
