import csv
import datetime as dt
import json

from tests.docx_fixture import make_docx
from tests.profile_fixture import mini_profile
from tools.build_components import main
from tools.library import (CSV_COLUMNS, add_part, apply_custom, load_custom, new_part, replace_part,
                           write_part_dicts)
from tools.matching import load_parts
from tools.parts import Row

DAY = dt.date(2026, 11, 26)


def _rows():
    return [{"part_id": "EXB-dell-aaaa", "section": "exp_bullet", "entity": "dell", "group_heading": "", "label": "",
             "text": "Documented known issues.", "lang": "en", "keywords": ["Documentation"], "status": "verified",
             "status_note": "", "profile_facts": ["dell.docs"], "claim_group": "dell.docs", "uses": 3,
             "tracks": ["qa"], "first_seen": "2026-01-01", "last_seen": "2026-02-01", "sources": ["a.docx"]},
            {"part_id": "EXB-dell-bbbb", "section": "exp_bullet", "entity": "dell", "group_heading": "", "label": "",
             "text": "Answered tickets.", "lang": "en", "keywords": [], "status": "verified", "status_note": "",
             "profile_facts": [], "claim_group": "", "uses": 1, "tracks": ["qa"], "first_seen": "2026-01-01",
             "last_seen": "2026-01-01", "sources": ["a.docx"]}]


def test_new_part_shape():
    p = new_part("exp_bullet", "dell", " Docs ", "Wrote runbooks.", {"Documentation"}, status="verified", today=DAY)
    assert set(CSV_COLUMNS) <= set(p)
    assert p["part_id"].startswith("EXB-dell-") and p["label"] == "Docs" and p["lang"] == "en"
    assert p["sources"] == ["custom"] and p["uses"] == 0 and p["first_seen"] == "2026-11-26"
    unreviewed = new_part("exp_bullet", "dell", "", "Wrote runbooks.", set(), status=None)
    assert unreviewed["status"] == "unreviewed" and unreviewed["part_id"] != p["part_id"]


def test_add_and_replace_roundtrip(tmp_path):
    custom, parts = tmp_path / "custom_parts.json", tmp_path / "parts.csv"
    rows = _rows()
    write_part_dicts(rows, parts)
    assert load_parts(parts)[0]["keywords"] == ["Documentation"]

    added = new_part("exp_bullet", "dell", "", "Wrote runbooks.", {"Documentation"}, status="verified", today=DAY)
    rows = add_part(custom, parts, rows, added)
    assert [r["part_id"] for r in load_parts(parts)] == ["EXB-dell-aaaa", "EXB-dell-bbbb", added["part_id"]]
    assert load_custom(custom)["added"][0]["status"] == "verified"

    repl = new_part("exp_bullet", "dell", "", "Documented known issues in a wiki.", set(), status=None, today=DAY)
    rows = replace_part(custom, parts, rows, "EXB-dell-aaaa", repl)
    got = load_parts(parts)
    assert [r["part_id"] for r in got] == [repl["part_id"], "EXB-dell-bbbb", added["part_id"]]  # same place
    assert got[0]["claim_group"] == "dell.docs" and got[0]["profile_facts"] == ["dell.docs"]  # inherited
    data = load_custom(custom)
    assert data["retired"] == {"EXB-dell-aaaa": repl["part_id"]}
    assert {a["part_id"]: a["status"] for a in data["added"]} == {added["part_id"]: "verified",
                                                                  repl["part_id"]: None}
    assert data["added"][1]["replaces"] == "EXB-dell-aaaa"

    # replacing the replacement retires it too and points the oldest id at the newest
    newer = new_part("exp_bullet", "dell", "", "Kept a wiki of known issues.", set(), status="verified", today=DAY)
    replace_part(custom, parts, rows, repl["part_id"], newer)
    data = load_custom(custom)
    assert data["retired"] == {"EXB-dell-aaaa": newer["part_id"], repl["part_id"]: newer["part_id"]}
    assert repl["part_id"] not in {a["part_id"] for a in data["added"]}


def test_apply_custom_drops_retired_and_adds_once():
    row = Row(part_id="EXB-dell-aaaa", section="exp_bullet", entity="dell", group_heading="", label="", text="Old.",
              lang="en", uses=1, sources=["a.docx"], tracks=["qa"], first_seen="x", last_seen="x")
    added = {"part_id": "EXB-dell-cccc", "section": "exp_bullet", "entity": "dell", "label": "", "text": "New.",
             "lang": "en", "status": "verified", "profile_facts": ["dell.docs"], "claim_group": "dell.docs",
             "created": "2026-11-26"}
    out = apply_custom([row], {"added": [added, added], "retired": {"EXB-dell-aaaa": "EXB-dell-cccc"}})
    assert [r.part_id for r in out] == ["EXB-dell-cccc"]
    assert out[0].sources == ["custom"] and out[0].profile_facts == ("dell.docs",)


def test_build_keeps_custom_parts_and_their_status(tmp_path):
    folder = tmp_path / "root" / "קורות חיים אוטומטי" / "QA & Testing"
    folder.mkdir(parents=True)
    make_docx(folder / "a.docx", [
        [("Lior Masturov", True)], [("QA Engineer", False)],
        [("PROFESSIONAL EXPERIENCE", True)],
        [("2019-2020 | Technical Support Specialist | Dell Technologies", True)],
        [("• Documentation:", True), (" Documented known issues.", False)],
        [("EDUCATION & CERTIFICATIONS", True)], [("Ruppin Academic Center (2022-2025)", True)],
    ], modified="2026-08-17")
    out = tmp_path / "out"
    out.mkdir()
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps(mini_profile()), encoding="utf-8")
    args = ["--root", str(tmp_path / "root"), "--out", str(out), "--profile", str(profile)]
    assert main(args) == 0
    old = next(r for r in load_parts(out / "resume_parts.csv") if r["section"] == "exp_bullet")

    rows = load_parts(out / "resume_parts.csv")
    mine = new_part("exp_bullet", "dell", "", "Kept a wiki of known issues.", set(), status="verified",
                    profile_facts=["dell.docs"], claim_group="dell.docs", today=DAY)
    loose = new_part("exp_bullet", "dell", "", "Answered tickets.", set(), status=None, today=DAY)
    rows = replace_part(out / "custom_parts.json", out / "resume_parts.csv", rows, old["part_id"], mine)
    add_part(out / "custom_parts.json", out / "resume_parts.csv", rows, loose)

    assert main(args) == 0  # rebuild from the resumes: the GUI's changes survive
    with open(out / "resume_parts.csv", encoding="utf-8-sig", newline="") as f:
        by_id = {r["part_id"]: r for r in csv.DictReader(f)}
    assert old["part_id"] not in by_id
    assert by_id[mine["part_id"]]["status"] == "verified" and by_id[mine["part_id"]]["sources"] == "custom"
    assert by_id[mine["part_id"]]["claim_group"] == "dell.docs"
    assert by_id[loose["part_id"]]["status"] == "unreviewed"  # no chosen status, no cached verdict
