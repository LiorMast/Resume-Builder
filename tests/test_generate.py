import io
import zipfile
from pathlib import Path

from tests.fake_llm import FakeClient
from tests.profile_fixture import mini_profile
from tools.generate import generate_resume, to_docx, to_markdown
from tools.keywords import load_keywords
from tools.llm import JsonlCache, write_summary

KWS = load_keywords(Path(__file__).resolve().parent.parent / "components" / "keywords.json")


def _profile():
    p = mini_profile()
    p["basics"] = {"name": "Test Person", "label": "Support Engineer", "email": "t@example.com", "summary": "Base summary.",
                   "location": {"city": "Town"}, "profiles": []}
    p["work"][0]["facts"] += [{"id": "dell.linux", "text": "Patched Linux servers.", "status": "verified"},
                              {"id": "dell.win", "text": "Supported Windows users.", "status": "verified"},
                              {"id": "dell.help", "text": "Answered tickets.", "status": "verified"}]
    return p


def _row(pid, text, *, status="verified", section="exp_bullet", entity="dell", kws=(), facts=(), claim="", uses=1):
    return {"part_id": pid, "section": section, "entity": entity, "label": "", "text": text, "lang": "en",
            "status": status, "keywords": list(kws), "profile_facts": list(facts), "claim_group": claim, "uses": uses}


ROWS = [
    _row("EXB-1", "Kept Linux fleets patched and secure.", kws=["Linux"], facts=["dell.linux"], claim="dell.linux"),
    _row("EXB-2", "Ran Linux and SQL migrations.", status="unreviewed", kws=["Linux", "SQL"]),
    _row("EXB-3", "Led a team of 40.", status="embellished", kws=["Linux"]),
]


def test_uses_only_allowed_statuses_and_dedupes_facts():
    r = generate_resume("Linux admin", _profile(), ROWS, KWS)
    bullets = r["sections"][0]["entries"][0]["bullets"]
    sources = [b["source"] for b in bullets]
    assert sources[0] == "part:EXB-1"
    assert "fact:dell.linux" not in sources          # expressed by EXB-1
    assert "part:EXB-2" not in sources and "part:EXB-3" not in sources
    assert "fact:dell.sap" not in sources            # unconfirmed fact
    assert len(bullets) == 3                         # topped up to min_bullets with unmatched facts


def test_toggle_allows_unreviewed_but_never_embellished():
    r = generate_resume("Linux SQL", _profile(), ROWS, KWS, statuses={"verified", "unreviewed"})
    sources = [b["source"] for b in r["sections"][0]["entries"][0]["bullets"]]
    assert sources[0] == "part:EXB-2" and "part:EXB-3" not in sources


def test_dates_title_skills_and_gaps_come_from_profile():
    r = generate_resume("Linux, Kubernetes and Terraform", _profile(), ROWS, KWS)
    job = r["sections"][0]["entries"][0]
    assert job["title"] == "Technical Support Specialist — Dell Technologies" and job["dates"] == "2019–2020"
    assert r["title"] == "Support Engineer" and r["summary"]["text"] == "Base summary."
    md = to_markdown(r)
    assert "Linux" in md and "Kubernetes" not in md and "Terraform" not in md
    assert r["gaps"] == ["Kubernetes", "Terraform"] and "Linux" in r["matched"]
    assert "Languages: Hebrew (Native)" in md


def test_docx_is_a_valid_word_file():
    data = to_docx(generate_resume("Linux", _profile(), ROWS, KWS))
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    assert "Test Person" in xml and "PROFESSIONAL EXPERIENCE" in xml


def test_write_summary_uses_verified_facts_only_and_caches(tmp_path):
    client = FakeClient([{"summary": " Tailored summary. "}])
    cache = JsonlCache(tmp_path / "cache.jsonl")
    assert write_summary(client, _profile(), ["Linux"], cache)[0] == "Tailored summary."
    user = client.calls[0]["messages"][0]["content"]
    assert "Patched Linux servers." in user and "Worked with SAP." not in user and "Test Person" not in user
    assert write_summary(client, _profile(), ["Linux"], cache) == ("Tailored summary.", {})  # cached, no 2nd call
    assert len(client.calls) == 1
