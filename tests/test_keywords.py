import json
import re
from pathlib import Path

from tools.keywords import CATEGORIES, load_keywords, skill_token_stats, tag_keywords
from tools.parts import Row

KW_PATH = Path(__file__).resolve().parent.parent / "components" / "keywords.json"


def tags(text):
    return tag_keywords(text, load_keywords(KW_PATH))


def test_disambiguation():
    assert "React Native" in tags("Built with React Native (Expo)")
    assert "React" not in tags("Built with React Native (Expo)")
    assert "React" in tags("React web admin dashboard")
    assert "Java" not in tags("JavaScript and TypeScript")
    assert "JavaScript" in tags("JavaScript and TypeScript")
    t = tags("C#.NET developer")
    assert "C#" in t and ".NET" in t and "C" not in t
    assert "C" in tags("Python | C | Bash")
    assert "C++" in tags("C/C++ fundamentals") and "C" in tags("C/C++ fundamentals")
    t = tags("PostgreSQL, MySQL and NoSQL")
    assert "SQL" not in t and {"PostgreSQL", "MySQL", "NoSQL"} <= set(t)
    assert "SQL" in tags("Diagnosing issues in SQL-based information systems")
    assert "Node.js" in tags("NodeJS services")
    assert "GitHub" in tags("GitHub Actions") and "Git" not in tags("GitHub Actions")
    assert "LESS" not in tags("less than a year")


def test_hebrew_prefix():
    assert "Documentation" in tags("ניהול ידע ותיעוד טכני")
    assert "Troubleshooting" in tags("פתרון תקלות טכניות")
    assert "Databases" in tags("תכנון מסדי נתונים ושאילתות SQL")


def test_hints_only_skip_regexes_that_cannot_match():
    kws = load_keywords(KW_PATH)
    text = "TECHNICAL\n  Support,  ci/cd and ניהול ידע ותיעוד; react native, C/C++ and node.JS"
    assert tag_keywords(text, kws) == sorted({k.name for k in kws if k.regex.search(text)})


def test_keywords_json_valid():
    data = json.loads(KW_PATH.read_text(encoding="utf-8"))
    assert len(data) >= 150
    for name, entry in data.items():
        assert entry["category"] in CATEGORIES, name
        assert entry.get("aliases") or entry.get("pattern"), name
        for alias in entry.get("aliases", []):
            assert alias.strip() == alias and alias, (name, alias)
        if entry.get("pattern"):
            re.compile(entry["pattern"])
    lowered = [n.casefold() for n in data]
    assert len(lowered) == len(set(lowered))


def test_skill_token_stats_weights_by_uses():
    rows = [Row("SKL-gen-1", "skills_line", "", "", "Cloud", "AWS | Docker, Kubernetes", "en", 3, [], [], "", ""),
            Row("EXB-dell-1", "exp_bullet", "dell", "", "", "AWS | ignored", "en", 9, [], [], "", "")]
    assert skill_token_stats(rows) == {"AWS": 3, "Docker": 3, "Kubernetes": 3}


def _kw():
    from tools.keywords import Keyword
    return [Keyword("Docker", "DevOps", re.compile(r"(?i)\bdocker\b"), ("Docker",)),
            Keyword("AWS", "Cloud", re.compile(r"\bAWS\b"), ("AWS",))]


def test_coverage_weights_unmapped_tokens():
    from collections import Counter
    from tools.keywords import coverage
    ratio, unmapped = coverage(Counter({"Docker": 6, "AWS": 2, "Teamwork": 2}), _kw())
    assert ratio == 0.8
    assert unmapped == {"Teamwork": 2}


def test_build_keyword_index():
    from tools.keywords import build_keyword_index
    a = Row("EXB-dell-1", "exp_bullet", "dell", "", "", "Docker", "en", 3, ["x.docx", "y.docx"], [], "", "",
            keywords=("Docker",), status="verified")
    b = Row("SKL-gen-2", "skills_line", "", "", "", "Docker", "en", 1, ["z.docx"], [], "", "",
            keywords=("Docker",), status="unconfirmed")
    idx = {d["keyword"]: d for d in build_keyword_index([a, b], _kw(), {"Docker": "evidenced"})}
    d = idx["Docker"]
    assert (d["n_parts"], d["n_verified"], d["n_resumes"], d["profile_tier"]) == (2, 1, 3, "evidenced")
    assert d["verified_part_ids"] == "EXB-dell-1"
    assert d["sections"] == "exp_bullet:1; skills_line:1"
    assert idx["AWS"]["n_parts"] == 0
