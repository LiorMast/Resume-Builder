"""Job titles: cleaning a posting's title, recognising its group in the title dictionary, suggesting others."""
from pathlib import Path

import pytest

from tools.keywords import load_keywords
from tools.titles import alternatives, clean_title, default_titles, match_title, parse_titles, resume_title

COMPONENTS = Path(__file__).resolve().parent.parent / "components"
KWS = load_keywords(COMPONENTS / "keywords.json")
TITLES = parse_titles(default_titles())


def group(text):
    found = match_title(text, TITLES)
    return found.name if found else ""


@pytest.mark.parametrize("posting, title", [
    ("Software Engineer", "Software Engineer"),
    ("24531 - Junior Deployment Engineer", "Deployment Engineer"),
    ("Junior Backend Developer, Beer7, IL", "Backend Developer"),
    ("AI Agent Developer(25922)", "AI Agent Developer"),
    ("Software Developer Intern", "Software Developer"),
    ("Software Development Engineer 2027", "Software Development Engineer"),
    ("Backend Engineer Mid/Junior", "Backend Engineer"),
    ("Principal/Senior Principal Software Engineer- Cortex Detection team", "Software Engineer"),
    ("IT & Junior DevOps Engineer", "IT & DevOps Engineer"),
    ("Junior Automation and Frontend  Developer - Maternity Leave Replacement (6 months)",
     "Automation and Frontend Developer"),
    ("Junior Firmware SW Engineer", "Firmware Software Engineer"),
    ("24128 - Software Configuration Management (SCM) Engineer", "Software Configuration Management Engineer"),
    ("senior Node.js /typescript Developer", "Node.js/typescript Developer"),
    ("Senior FullStack Developer -.NET & React", "FullStack Developer"),
    ("Junior Full-Stack Developer", "Full-Stack Developer"),
    (".NET Developer", ".NET Developer"),
    ("Junior C# Software Developer", "C# Software Developer"),
    ("\u200eJunior Technical Support", "Technical Support"),
    ("QA Engineer חברת סטארטאפ ישראלית", "QA Engineer"),
    ("הזדמנות ללא ניסיון! C# Developer לחברה בתחום ה-Security", "C# Developer"),
])
def test_the_postings_title_is_cleaned(posting, title):
    assert clean_title(posting) == title


@pytest.mark.parametrize("posting", [
    "", "Integrator", "Junior Developer בחברת סטארט-אפ", "Backend Team Lead", "Security Product Manager",
    "בודק/ת תוכנה מנוסה", "מפתח/ת צד שרת",
    "Very Long Winded Interconnect Hardware Characterization And Validation Platform Engineer",
])
def test_an_unclear_title_is_left_out(posting):
    assert clean_title(posting) == ""


@pytest.mark.parametrize("posting, name", [
    ("Backend Software Engineer", "Backend Developer"),
    ("Junior Full-Stack Developer", "Full Stack Developer"),
    ("QA Automation Team Lead בחברת סטארט-אפ", "QA Automation Engineer"),       # longer than "QA" and "Automation"
    ("Junior QA Engineer בחברת סטארט-אפ בתחום ה-Cyber Storage", "QA Engineer"),
    ("AI Agent Developer(25922)", "AI Engineer"),
    ("Integrator", "Integration Engineer"),
    ("Junior Android SW Engineer", "Mobile Developer"),
    ("בודק/ת תוכנה מנוסה", "QA Engineer"),
    ("דרוש /ה בודק /ת תוכנה לארגון ממשלתי", "QA Engineer"),
    ("מפתח.ת צד שרת", "Backend Developer"),
    ("מפתח/ת אוטומציה", "Automation Engineer"),
    ("Junior Developer בחברת סטארט-אפ", ""),
    ("Office Manager", ""),
])
def test_a_title_belongs_to_the_group_with_its_longest_alias(posting, name):
    assert group(posting) == name


def test_the_first_group_wins_a_tie():
    titles = parse_titles({"A": {"aliases": ["Data Person"], "keywords": []},
                           "B": {"aliases": ["Some Person"], "keywords": []}})
    assert match_title("Some Person, Data Person", titles).name == "A"


def test_the_seed_dictionary_uses_known_keywords_and_lists_a_title_once():
    names = {k.name for k in KWS}
    listed = [a.casefold() for t in TITLES for a in (t.name, *t.aliases)]
    assert len(TITLES) >= 20 and len(listed) == len(set(listed))
    for t in TITLES:
        assert t.keywords and not t.keywords - names, t.name


@pytest.mark.parametrize("posting, picked, title, name", [
    ("Junior Backend Engineer", "", "Backend Engineer", "Backend Developer"),    # as the posting words it
    ("בודק/ת תוכנה מנוסה", "", "QA Engineer", "QA Engineer"),                     # nothing in English: the group's name
    ("Junior Developer בחברת סטארט-אפ", "", "", ""),
    ("Backend Engineer", "Data Engineer", "Data Engineer", "Data Engineer"),      # the pick decides the group too
    ("Backend Engineer", "Wizard", "Wizard", "Backend Developer"),                # unless no group has it
])
def test_the_resume_title_and_its_group(posting, picked, title, name):
    found, its_group = resume_title(posting, TITLES, picked)
    assert (found, its_group.name if its_group else "") == (title, name)


def test_alternatives_are_the_groups_readable_titles():
    backend = match_title("Backend Software Engineer", TITLES)
    found = alternatives(backend, {"Backend Development"}, KWS)
    assert found[0] == "Backend Developer" and "Backend Engineer" in found
    assert "Backend" not in found                                # only there to recognise a title by
    assert not any("א" <= ch <= "ת" for title in found for ch in title)


def test_alternatives_leave_out_skills_the_posting_does_not_ask_for():
    software = match_title("C# Software Developer", TITLES)
    found = alternatives(software, {"C#", "Software Engineering"}, KWS)
    assert "C# Developer" in found and "Software Developer" in found
    assert "Java Developer" not in found
