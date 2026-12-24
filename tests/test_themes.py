"""Resume themes: every folder in themes/ is checked here, so a new theme needs no test of its own."""
import json
import re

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
    assert themes.check(theme) == [] and theme["description"] and theme["css"].strip()
    assert theme["built_in"] and not theme["own"]


@pytest.mark.parametrize("theme", themes.all_themes(), ids=lambda t: t["id"])
def test_sizes_and_colours_are_settings_at_the_top(theme):
    """What the theme editor's controls change: a size or colour written inside a rule would ignore them."""
    _, _, rules = re.sub(r"/\*.*?\*/", "", theme["css"], flags=re.S).partition("{")
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b|rgb\(|font-size:[^;]*", rules) == []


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


# ---------------------------------------------------------------- your own themes, saved by the app
MINE = {"name": "My Modern", "description": "Mine.", "margins": {"x": 0.5, "y": 1}, "first": ["SKILLS"],
        "side": ["CONTACT", "EDUCATION & CERTIFICATIONS"], "css": "--ink: #123456;\nh1 { color: var(--ink) }"}


def _own() -> list[str]:
    return sorted(p.name for p in themes.own_folder().iterdir())


def test_a_new_theme_is_yours_and_listed_with_the_others():
    made = themes.create(MINE)
    assert made == {**MINE, "id": "my-modern", "built_in": False, "own": True}
    assert themes.get_theme("my-modern") == made and "my-modern" in themes.theme_ids()
    assert not (themes.FOLDER / "my-modern").exists()  # never among the ones in the repository


@pytest.mark.parametrize("name, theme_id", [("Modern", "modern-2"), ("  C++ / Bold! ", "c-bold"), ("ערכה שלי", "theme"),
                                            ("../../etc", "etc")])
def test_a_new_theme_gets_an_id_of_its_own(name, theme_id):
    assert themes.create({**MINE, "name": name})["id"] == theme_id
    assert _own() == [theme_id]


def test_ids_of_the_same_name_count_up():
    assert [themes.create(MINE)["id"] for _ in range(3)] == ["my-modern", "my-modern-2", "my-modern-3"]


def test_an_edited_built_in_is_kept_beside_the_original_and_can_be_reset():
    original = themes.get_theme("modern")
    edited = themes.save("modern", {**original, "name": "Modern!", "css": "h1 { color: red }"})
    assert (edited["built_in"], edited["own"], edited["css"]) == (True, True, "h1 { color: red }")
    assert themes.get_theme("modern")["name"] == "Modern!" and themes.theme_ids().count("modern") == 1
    themes.remove("modern")
    assert themes.get_theme("modern") == original and _own() == []


def test_removing_a_theme_keeps_other_files_in_its_folder():
    folder = themes.own_folder() / themes.create(MINE)["id"]
    (folder / "notes.txt").write_text("mine")
    themes.remove("my-modern")
    assert "my-modern" not in themes.theme_ids() and [p.name for p in folder.iterdir()] == ["notes.txt"]


@pytest.mark.parametrize("change, problem", [
    ({"name": "  "}, "name"), ({"name": "x" * 61}, "name"), ({"name": None}, "name"), ({"description": 3}, "description"),
    ({"margins": {"x": 0.1, "y": 1}}, "margins"), ({"margins": {"x": 1}}, "margins"), ({"margins": {"x": True, "y": 1}}, "margins"),
    ({"margins": {"x": float("nan"), "y": 1}}, "margins"), ({"margins": [1, 1]}, "margins"),
    ({"first": ["HOBBIES"]}, "HOBBIES"), ({"first": ["CONTACT"], "side": []}, "CONTACT"), ({"first": "SKILLS"}, "list"),
    ({"side": [["SKILLS"]]}, "SKILLS"), ({"side": ["SKILLS"]}, "twice"), ({"first": ["SKILLS", "SKILLS"]}, "twice"),
    ({"css": None}, "CSS"), ({"css": "h1 { color: red"}, "brace"), ({"css": "} body { display: none } .x {"}, "brace")])
def test_check_names_what_is_wrong(change, problem):
    [found] = themes.check({**MINE, **change})
    assert problem in found


@pytest.mark.parametrize("css", ["", "/* } */ h1 { color: red }", "h1::before { content: '}' }", 'h1::before { content: "\\"}" }',
                                 "@media print { h1 { color: red } }"])
def test_check_counts_only_real_braces(css):
    assert themes.check({**MINE, "css": css}) == []


def test_check_lists_every_missing_part():
    assert len(themes.check({})) == 6
