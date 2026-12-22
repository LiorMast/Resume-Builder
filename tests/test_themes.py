"""Resume themes: every folder in themes/ is checked here, so a new theme needs no test of its own."""
import json

import pytest

from backend import themes
from backend.resumes import clean_options
from tools.repository import resume_id

IDS = [t["id"] for t in themes.all_themes()]


def test_classic_comes_first_and_is_the_fallback():
    assert IDS[0] == themes.DEFAULT == "classic" and {"modern", "compact", "academic", "sidebar", "banner", "forest", "coral", "midnight"} <= set(IDS)
    assert themes.get_theme("no-such-theme")["id"] == themes.get_theme(None)["id"] == "classic"
    assert themes.get_theme("modern")["id"] == "modern"


@pytest.mark.parametrize("theme", themes.all_themes(), ids=lambda t: t["id"])
def test_theme_is_complete(theme):
    raw = json.loads((themes.FOLDER / theme["id"] / "theme.json").read_text("utf-8"))
    assert set(raw) <= {"name", "description", "margins", "first", "side"}, "unknown key in theme.json"
    assert theme["name"] and theme["description"] and theme["css"].strip()
    assert set(theme["margins"]) == {"x", "y"} and all(0.25 <= m <= 1.5 for m in theme["margins"].values())
    assert set(theme["first"]) <= set(themes.SECTIONS)
    assert set(theme["side"]) <= {*themes.SECTIONS, themes.CONTACT}
    assert not set(theme["first"]) & set(theme["side"])


def test_themes_are_read_from_their_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(themes, "FOLDER", tmp_path)
    for name in ("classic", "mine"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "theme.json").write_text(json.dumps({"name": name.title()}))
        (tmp_path / name / "theme.css").write_text("h2 { color: red }")
    (tmp_path / "README.md").write_text("not a theme")
    assert [t["id"] for t in themes.all_themes()] == ["classic", "mine"]
    mine = themes.get_theme("mine")
    assert mine["name"] == "Mine" and mine["css"] == "h2 { color: red }"
    assert mine["first"] == mine["side"] == [] and mine["margins"] == {"x": 0.7, "y": 0.6}


def test_option_takes_only_known_themes():
    assert clean_options(None)["theme"] == "classic"
    assert clean_options({"theme": "sidebar"})["theme"] == "sidebar"
    assert clean_options({"theme": "../sidebar"})["theme"] == clean_options({"theme": ["x"]})["theme"] == "classic"


def test_same_text_in_another_theme_is_another_version():
    resume = {"name": "A", "contact": [], "title": "T", "summary": {"text": "", "status": "verified"}, "sections": []}
    old = resume_id("posting", resume)
    assert resume_id("posting", {**resume, "theme": "classic"}) == old  # versions saved before themes keep their id
    assert resume_id("posting", {**resume, "theme": "modern"}) != old
