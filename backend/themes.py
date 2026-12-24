"""Resume themes. A theme is a folder with theme.json (its name and structure) and theme.css (its look). Those in themes/
come with the app; the ones you make or change in the app are kept in a folder of your own, where one named like a
built-in theme takes its place. They are read on every call, so an edited theme shows on the next page load;
themes/README.md is the guide."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from tools.generate import H_EDUCATION, H_EXPERIENCE, H_MILITARY, H_PROJECTS, H_SKILLS

FOLDER = Path(__file__).resolve().parent.parent / "themes"
DEFAULT = "classic"
SECTIONS = (H_EXPERIENCE, H_PROJECTS, H_EDUCATION, H_MILITARY, H_SKILLS)  # what `first` and `side` may name
CONTACT = "CONTACT"  # `side` may name this too: the contact details, otherwise under the name
FIELDS = ("name", "description", "margins", "first", "side")  # theme.json; the CSS is a file of its own
MARGIN_LIMITS = (0.25, 1.5)  # inches
MAX_NAME, MAX_DESCRIPTION, MAX_CSS = 60, 300, 100_000


def own_folder() -> Path:
    """Where your own themes are (RESUME_THEMES_DIR, else ~/.local/share/resume-builder/themes)."""
    return Path(os.environ.get("RESUME_THEMES_DIR") or Path.home() / ".local/share/resume-builder/themes")


def _folders() -> dict[str, Path]:
    """Each theme's folder by its id, the default first, then A to Z. Yours win over a built-in one of the same id."""
    found = {p.parent.name: p.parent for root in (FOLDER, own_folder()) for p in root.glob("*/theme.json")}
    return dict(sorted(found.items(), key=lambda item: (item[0] != DEFAULT, item[0])))


def _load(folder: Path) -> dict:
    """The theme, with whether it comes with the app (`built_in`) and whether you made or changed it (`own`)."""
    return {"id": folder.name, "description": "", "margins": {"x": 0.7, "y": 0.6}, "first": [], "side": [],
            **json.loads((folder / "theme.json").read_text("utf-8")),
            "css": (folder / "theme.css").read_text("utf-8"),
            "built_in": (FOLDER / folder.name / "theme.json").exists(), "own": folder.parent == own_folder()}


def theme_ids() -> list[str]:
    return list(_folders())


def all_themes() -> list[dict]:
    return [_load(folder) for folder in _folders().values()]


def get_theme(theme_id: str | None) -> dict:
    """The theme, or the default when there is none by that name (its folder may be gone since a resume was saved)."""
    folders = _folders()
    return _load(folders.get(theme_id) or folders[DEFAULT])


# ---------------------------------------------------------------- your own themes
def save(theme_id: str, theme: dict) -> dict:
    """Write a theme that `check` passed to your folder."""
    folder = own_folder() / theme_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "theme.css").write_text(theme["css"], "utf-8")
    (folder / "theme.json").write_text(
        json.dumps({k: theme[k] for k in FIELDS}, indent=2, ensure_ascii=False) + "\n", "utf-8")
    return _load(folder)


def create(theme: dict) -> dict:
    """Save a new theme, under an id made from its name."""
    base = re.sub(r"[^a-z0-9]+", "-", theme["name"].lower()).strip("-") or "theme"
    taken = set(theme_ids())
    return save(next(i for i in (base, *(f"{base}-{n}" for n in range(2, len(taken) + 3))) if i not in taken), theme)


def remove(theme_id: str) -> None:
    """Delete your copy of a theme: one you made is gone, a built-in one is as it came again."""
    folder = own_folder() / theme_id
    for name in ("theme.json", "theme.css"):
        (folder / name).unlink(missing_ok=True)
    if not any(folder.iterdir()):
        folder.rmdir()


_NOT_CODE = re.compile(r"""/\*[\s\S]*?(?:\*/|\Z)|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\\.""")


def _balanced(css: str) -> bool:
    """Every brace is closed, and none closes the block the sheet nests the CSS in (it would then style the whole app)."""
    depth = 0
    for brace in re.findall(r"[{}]", _NOT_CODE.sub("", css)):
        depth += 1 if brace == "{" else -1
        if depth < 0:
            return False
    return depth == 0


def _is_margin(value) -> bool:
    low, high = MARGIN_LIMITS
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high


def check(theme: dict) -> list[str]:
    """What keeps a theme from being saved, as sentences for the user."""
    problems = []
    name, description, margins, css = (theme.get(k) for k in ("name", "description", "margins", "css"))
    if not isinstance(name, str) or not 0 < len(name.strip()) <= MAX_NAME:
        problems.append(f"Give the theme a name of up to {MAX_NAME} characters.")
    if not isinstance(description, str) or len(description) > MAX_DESCRIPTION:
        problems.append(f"The description can be up to {MAX_DESCRIPTION} characters.")
    if not isinstance(margins, dict) or set(margins) != {"x", "y"} or not all(map(_is_margin, margins.values())):
        problems.append("The margins must be {} to {} inches.".format(*MARGIN_LIMITS))
    placed = []
    for key, known in (("first", SECTIONS), ("side", (*SECTIONS, CONTACT))):
        value = theme.get(key)
        if not isinstance(value, list):
            problems.append(f"'{key}' must be a list of section headings.")
            continue
        if unknown := [h for h in value if h not in known]:
            problems.append(f"'{key}' can't have {', '.join(map(str, unknown))}.")
        placed += value
    if any(placed.count(h) > 1 for h in placed):
        problems.append("A section is placed twice.")
    if not isinstance(css, str) or len(css) > MAX_CSS:
        problems.append(f"The CSS must be text of up to {MAX_CSS:,} characters.")
    elif not _balanced(css):
        problems.append("The CSS has a brace { or } without its pair.")
    return problems
