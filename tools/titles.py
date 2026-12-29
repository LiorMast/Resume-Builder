"""Job titles: cleaning the one a posting gives, and the title dictionary (components/titles.json), which groups similar
titles and names the keywords that go with each group."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from tools.keywords import _alias_regex, tag_keywords

SEED = Path(__file__).resolve().parent.parent / "components" / "titles.json"
MAX_LENGTH = 60

_INVISIBLE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")  # text-direction marks
_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_GENDER = re.compile(r"(?<=[֐-׿])\s*[/.]\s*(?:ית|ות|ת|ה)(?![֐-׿])")  # בודק/ת, מפתח.ת, דרוש /ה, בודקי/ות
_SEPARATORS = re.compile(r"[-–—_/|,()\[\]]+")

# Where a posting's title breaks into pieces: Hebrew text, a dash beside a space, and , | : !
_BREAK = re.compile(r"[֐-׿][֐-׿\s\"'׳״.\-]*|\s[-–—]+|[-–—]+\s|[|,()\[\]:!–—]")
_LEVEL = re.compile(  # level words, years and job numbers
    r"(?<![\w#+])(?:(?:team|tech) lead(?:er)?|senior|sr\.?|junior|jr\.?|staff|principal|lead|experienced|expert"
    r"|mid(?:[- ]level)?|entry[- ]level|associate|graduate|student|intern(?:ship)?|i{2,3}|20\d\d|\d{4,})(?![\w#+])",
    re.I)
_ROLE = re.compile(
    r"(?<!\w)(?:engineer|developer|programmer|architect|tester|analyst|scientist|administrator|specialist|technician"
    r"|integrator|researcher|consultant|builder|operator|support)(?!\w)", re.I)
_SMALL_WORDS = {"and", "of", "for", "in", "with"}


def _without_level(text: str) -> str:
    text = re.sub(r"\s*/\s*", "/", _LEVEL.sub(" ", text))
    text = " ".join(re.sub(r"(?<!\w)SW(?!\w)", "Software", text).split()).strip(" /-&,")
    return re.sub(r"^(?:and|of|for)\s+", "", text)


def clean_title(job_title: str) -> str:
    """The role a posting's title names, as the posting words it: "24531 - Junior Deployment Engineer" gives
    "Deployment Engineer". '' when it names none in English, or only a lone "Developer"."""
    text = _BRACKETS.sub(" ", _INVISIBLE.sub("", job_title))
    for piece in _BREAK.split(text):
        piece = _without_level(piece)
        roles = list(_ROLE.finditer(piece))
        if not roles:
            continue
        words = piece[:roles[-1].end()].split()
        title = " ".join(w if w in _SMALL_WORDS else w[:1].upper() + w[1:] for w in words)
        if len(words) > 1 and len(title) <= MAX_LENGTH:
            return title
    return ""


def short_title(text: str) -> str:
    """A title someone else wrote (the AI), as it may head a resume: its first line without level words; '' when that is
    too long or not in English."""
    title = _without_level(next(iter(text.strip().splitlines()), ""))
    return title if len(title) <= MAX_LENGTH and not re.search("[֐-׿]", title) else ""


# ---------------------------------------------------------------- the title dictionary
@dataclass(frozen=True)
class TitleGroup:
    name: str
    aliases: tuple[str, ...]
    keywords: frozenset[str]
    patterns: tuple[tuple[int, re.Pattern], ...]  # (length, regex) of the name and each alias


def default_titles() -> dict:
    """The title dictionary to start from, until one is saved."""
    return json.loads(SEED.read_text(encoding="utf-8"))


def comparable(text: str) -> str:
    """A title with hyphens and other separators as spaces, and no Hebrew gender endings."""
    return " ".join(_SEPARATORS.sub(" ", _GENDER.sub("", _INVISIBLE.sub("", text))).split())


def parse_titles(data: dict) -> list[TitleGroup]:
    """Compile a title dictionary ({group: {aliases, keywords}}, the titles.json format)."""
    out = []
    for name, entry in data.items():
        aliases = tuple(entry.get("aliases", []))
        texts = [t for t in map(comparable, (name, *aliases)) if t]
        out.append(TitleGroup(name, aliases, frozenset(entry.get("keywords", [])), tuple(
            (len(t), re.compile(_alias_regex(t), re.I | re.ASCII)) for t in texts)))
    return out


def match_title(text: str, titles: list[TitleGroup]) -> TitleGroup | None:
    """The group a title belongs to: the one with the longest name or alias found in it, the first on a tie."""
    text, best, longest = comparable(text), None, 0
    for group in titles:
        for length, pattern in group.patterns:
            if length > longest and pattern.search(text):
                best, longest = group, length
    return best


def resume_title(job_title: str, titles: list[TitleGroup], picked: str = "") -> tuple[str, TitleGroup | None]:
    """The title of a job's resume and the group it belongs to: the `picked` one, the posting's as it words it, or its
    group's name. ('', None) when the posting's title is unclear."""
    group = match_title(picked, titles) or match_title(job_title, titles)
    return picked or clean_title(job_title) or (group.name if group else ""), group


def alternatives(group: TitleGroup, wanted: set[str], keywords) -> list[str]:
    """The group's titles that could head a resume: its name, then the aliases that name a role in English. One naming a
    skill that neither the posting (`wanted`) nor the group asks for is left out ("Java Developer" for a C# job)."""
    asked = set(wanted) | group.keywords
    return [t for t in (group.name, *group.aliases)
            if clean_title(t) == t and set(tag_keywords(t, keywords)) <= asked]
