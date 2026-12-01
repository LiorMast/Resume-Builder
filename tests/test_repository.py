import json
from pathlib import Path

from tests.profile_fixture import mini_profile
from tools.generate import generate_resume
from tools.keywords import load_keywords
from tools.repository import load_repository, make_record, resume_id, retarget, suggest

KWS = load_keywords(Path(__file__).resolve().parent.parent / "components" / "keywords.json")


def _row(pid, text, kws):
    return {"part_id": pid, "section": "exp_bullet", "entity": "dell", "label": "", "text": text, "lang": "en",
            "status": "verified", "keywords": list(kws), "profile_facts": [], "claim_group": "", "uses": 1}


ROWS = [_row("EXB-1", "Patched Linux servers with Python scripts.", ["Linux", "Python"]),
        _row("EXB-2", "Wrote SQL reports for support.", ["SQL"])]


def _resume(posting):
    p = mini_profile()
    p["basics"] = {"name": "Test Person", "label": "Support Engineer", "summary": "Base summary."}
    return generate_resume(posting, p, ROWS, KWS)


def test_record_is_json_safe():
    r = _resume("Linux and Python")
    r["sections"][0]["entries"][0]["bullets"][0]["extra"] = {"b", "a"}
    rec = make_record("Linux and Python", r, KWS)
    assert rec["resume"]["sections"][0]["entries"][0]["bullets"][0]["extra"] == ["a", "b"]
    assert json.loads(json.dumps(rec)) == rec
    assert set(rec["posting_keywords"]) >= {"Linux", "Python"}
    assert rec["title"] == r["title"] and rec["id"] == resume_id("Linux and Python", r)


def test_same_content_same_id_changed_content_new_id():
    r = _resume("Linux and Python")
    a = make_record("Linux and Python", r, KWS)
    assert make_record("Linux and Python", r, KWS)["id"] == a["id"]
    r["summary"]["text"] = "Changed summary."
    assert make_record("Linux and Python", r, KWS)["id"] != a["id"]


def test_load_newest_first_and_skips_bad_files(tmp_path):
    for i, posting in enumerate(["Linux", "SQL"]):
        rec = make_record(posting, _resume(posting), KWS, saved_at=f"2026-01-0{i + 1}T00:00:00")
        (tmp_path / f"{rec['id']}.json").write_text(json.dumps(rec), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "other.json").write_text(json.dumps({"id": "nope"}), encoding="utf-8")
    assert [r["posting"] for r in load_repository(tmp_path)] == ["SQL", "Linux"]
    assert load_repository(tmp_path / "missing") == []


def test_suggest_ranks_by_coverage_then_posting_similarity():
    linux = make_record("Linux", _resume("Linux"), KWS, saved_at="2026-01-01T00:00:00")
    both = make_record("Linux and Python and SQL", _resume("Linux and Python and SQL"), KWS,
                       saved_at="2026-01-02T00:00:00")
    entries = [both, linux]
    got = suggest(entries, {"Linux", "Python", "SQL"}, KWS)
    assert got[0]["id"] == both["id"]
    assert set(got[0]["matched"]) == {"Linux", "Python", "SQL"} and got[0]["missing"] == []
    # Both resumes cover Linux; the posting closer to the new one wins the tie.
    got = suggest(entries, {"Linux"}, KWS)
    assert [g["id"] for g in got] == [linux["id"], both["id"]]
    assert suggest(entries, {"Kubernetes"}, KWS) == []
    assert suggest(entries, set(), KWS) == []


def test_retarget_rescores_for_the_new_posting():
    r = _resume("Linux")
    new = retarget(r, {"SQL", "Kubernetes"}, KWS)
    assert new["wanted"] == ["Kubernetes", "SQL"]
    assert new["matched"] == ["SQL"] and new["gaps"] == ["Kubernetes"]
    bullets = [b for s in new["sections"] for e in s["entries"] for b in e["bullets"]]
    assert all(set(b["matched"]) <= {"SQL"} for b in bullets)
    assert r["wanted"] == ["Linux"]  # the original is untouched
