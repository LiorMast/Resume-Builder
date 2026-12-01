import datetime as dt

from tests.docx_fixture import make_docx
from tests.profile_fixture import mini_profile
from tools.build_components import run_build
from tools.library import CSV_COLUMNS, add_part, apply_custom, new_part, replace_part
from tools.llm import JsonlCache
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


def test_add_and_replace():
    rows = _rows()
    added = new_part("exp_bullet", "dell", "", "Wrote runbooks.", {"Documentation"}, status="verified", today=DAY)
    custom, rows = add_part({}, rows, added)
    assert [r["part_id"] for r in rows] == ["EXB-dell-aaaa", "EXB-dell-bbbb", added["part_id"]]
    assert custom["added"][0]["status"] == "verified"

    repl = new_part("exp_bullet", "dell", "", "Documented known issues in a wiki.", set(), status=None, today=DAY)
    custom, rows = replace_part(custom, rows, "EXB-dell-aaaa", repl)
    assert [r["part_id"] for r in rows] == [repl["part_id"], "EXB-dell-bbbb", added["part_id"]]  # same place
    assert rows[0]["claim_group"] == "dell.docs" and rows[0]["profile_facts"] == ["dell.docs"]  # inherited
    assert custom["retired"] == {"EXB-dell-aaaa": repl["part_id"]}
    assert {a["part_id"]: a["status"] for a in custom["added"]} == {added["part_id"]: "verified",
                                                                    repl["part_id"]: None}
    assert custom["added"][1]["replaces"] == "EXB-dell-aaaa"

    # replacing the replacement retires it too and points the oldest id at the newest
    newer = new_part("exp_bullet", "dell", "", "Kept a wiki of known issues.", set(), status="verified", today=DAY)
    custom, rows = replace_part(custom, rows, repl["part_id"], newer)
    assert custom["retired"] == {"EXB-dell-aaaa": newer["part_id"], repl["part_id"]: newer["part_id"]}
    assert repl["part_id"] not in {a["part_id"] for a in custom["added"]}


def test_add_part_leaves_its_inputs_alone():
    rows = _rows()
    custom = {"added": [], "retired": {}}
    add_part(custom, rows, new_part("exp_bullet", "dell", "", "Wrote runbooks.", set(), status=None))
    assert custom == {"added": [], "retired": {}} and len(rows) == 2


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

    def build(custom):
        return run_build(tmp_path / "root", profile=mini_profile(), keywords_data=None, custom=custom,
                         overrides={}, cache=JsonlCache(tmp_path / "c.jsonl")).rows

    first = build({})
    old = next(r for r in first if r.section == "exp_bullet")
    rows = [{k: getattr(r, k) for k in CSV_COLUMNS} for r in first]
    mine = new_part("exp_bullet", "dell", "", "Kept a wiki of known issues.", set(), status="verified",
                    profile_facts=["dell.docs"], claim_group="dell.docs", today=DAY)
    loose = new_part("exp_bullet", "dell", "", "Answered tickets.", set(), status=None, today=DAY)
    custom, rows = replace_part({}, rows, old.part_id, mine)
    custom, rows = add_part(custom, rows, loose)

    by_id = {r.part_id: r for r in build(custom)}  # rebuild from the resumes: the app's changes survive
    assert old.part_id not in by_id
    assert by_id[mine["part_id"]].status == "verified" and by_id[mine["part_id"]].sources == ["custom"]
    assert by_id[mine["part_id"]].claim_group == "dell.docs"
    assert by_id[loose["part_id"]].status == "unreviewed"  # no chosen status, no cached verdict
