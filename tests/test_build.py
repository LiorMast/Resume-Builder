import csv

import pytest

from tests.docx_fixture import make_docx
from tests.profile_fixture import mini_profile
from tools.build_components import run_build
from tools.library import CSV_COLUMNS, write_part_dicts
from tools.llm import JsonlCache
from tools.matching import load_parts

BASE_DOC = [
    [("Lior Masturov", True)], [("QA Engineer", False)], [("✉️ x@y.com | 📞 0500000000", False)],
    [("EXECUTIVE SUMMARY", True)], [("Software engineer.", False)],
    [("PROFESSIONAL EXPERIENCE", True)],
    [("2019-2020 | Technical Support Specialist | Dell Technologies", True)],
    [("• Documentation:", True), (" Documented known issues.", False)],
    [("EDUCATION & CERTIFICATIONS", True)], [("Ruppin Academic Center (2022-2025)", True)],
]


def _tree(tmp_path, paras=BASE_DOC):
    folder = tmp_path / "root" / "קורות חיים אוטומטי" / "QA & Testing"
    folder.mkdir(parents=True)
    make_docx(folder / "a.docx", paras, modified="2026-08-17")
    return tmp_path / "root"


def _build(tmp_path, root, **kw):
    args = {"profile": None, "keywords_data": None, "custom": {}, "overrides": {},
            "cache": JsonlCache(tmp_path / "c.jsonl"), **kw}
    return run_build(root, **args)


def test_write_part_dicts_roundtrip(tmp_path):
    row = {"part_id": "EXB-dell-1234abcd", "section": "exp_bullet", "entity": "dell", "group_heading": "תמיכה",
           "label": "Docs", "text": "שורה ראשונה\nsecond line; with a semicolon", "lang": "he", "uses": 2,
           "sources": ["QA & Testing/a.docx", "Cyber Security/b.docx"], "tracks": ["cyber", "qa"],
           "first_seen": "2026-08-01", "last_seen": "2026-09-01", "keywords": ["Documentation", "Linux"],
           "status": "", "status_note": "", "profile_facts": [], "claim_group": ""}
    path = tmp_path / "parts.csv"
    write_part_dicts([row], path)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, encoding="utf-8-sig", newline="") as f:
        got = list(csv.DictReader(f))
    assert list(got[0].keys()) == CSV_COLUMNS
    assert got[0]["keywords"] == "Documentation; Linux"
    assert load_parts(path)[0] == row


def test_build_on_fixture_tree(tmp_path):
    result = _build(tmp_path, _tree(tmp_path))
    assert result.exit_code == 0 and result.index is None
    assert {r.section for r in result.rows} == {"title", "summary", "exp_header", "exp_bullet", "edu_line"}
    bullet = next(r for r in result.rows if r.section == "exp_bullet")
    assert (bullet.entity, bullet.label, bullet.text) == ("dell", "Documentation", "Documented known issues.")


def test_build_tags_keywords_and_writes_index(tmp_path):
    root = _tree(tmp_path, [
        [("Lior Masturov", True)], [("QA Engineer", False)],
        [("PROFESSIONAL EXPERIENCE", True)],
        [("2019-2020 | Technical Support Specialist | Dell Technologies", True)],
        [("• Deployment:", True), (" Deployed patches across Windows and Linux.", False)],
        [("EDUCATION & CERTIFICATIONS", True)], [("Ruppin Academic Center (2022-2025)", True)],
        [("SKILLS SUMMARY", True)], [("Systems:", True), (" Linux | Windows | Teamwork", False)],
    ])
    result = _build(tmp_path, root, keywords_data={
        "Linux": {"category": "Systems & Networking", "aliases": ["Linux"]},
        "Windows": {"category": "Systems & Networking", "aliases": ["Windows"]}})
    rows = {r.section: r for r in result.rows}
    assert rows["exp_bullet"].keywords == ("Linux", "Windows")
    idx = {d["keyword"]: d for d in result.index}
    assert idx["Linux"]["n_parts"] == 2 and idx["Windows"]["n_resumes"] == 1


def _status_kwargs():
    return {"profile": mini_profile(),
            "keywords_data": {"Documentation": {"category": "Duties & Domains", "aliases": ["documented"]}},
            "overrides": {"guards": [{"regex": r"(?i)\b(senior|lead)\b", "sections": ["title"],
                                      "status": "embellished", "note": "seniority"}], "overrides": {}}}


def _status_tree(tmp_path):
    return _tree(tmp_path, [
        [("Lior Masturov", True)], [("Senior QA Lead", False)],
        [("PROFESSIONAL EXPERIENCE", True)],
        [("2019-2020 | Technical Support Specialist | Dell Technologies", True)],
        [("• Documentation:", True), (" Documented known issues.", False)],
        [("EDUCATION & CERTIFICATIONS", True)], [("Ruppin Academic Center (2022-2025)", True)],
    ])


def test_status_stage_without_llm(tmp_path):
    result = _build(tmp_path, _status_tree(tmp_path), **_status_kwargs())
    assert result.exit_code == 0
    rows = {r.section: r for r in result.rows}
    assert (rows["title"].status, rows["title"].status_note) == ("embellished", "seniority")
    assert rows["exp_bullet"].status == "unreviewed"
    assert "Status:" in result.report


def test_estimate_makes_no_calls(tmp_path):
    result = _build(tmp_path, _status_tree(tmp_path), estimate_only=True, **_status_kwargs())
    assert result.exit_code == 0 and result.rows is None
    assert "uncached parts" in result.report
    assert not (tmp_path / "c.jsonl").exists()


def test_the_provider_option_offers_claude_not_bedrock(capsys):
    from tools.build_components import _parse_args
    assert _parse_args(["--provider", "claude"]).provider == "claude"
    with pytest.raises(SystemExit):
        _parse_args(["--provider", "bedrock"])


def test_llm_without_credentials_exits_2(tmp_path):
    root = _status_tree(tmp_path)
    result = _build(tmp_path, root, llm=True, **_status_kwargs())
    assert result.exit_code == 2 and result.rows is None and "GEMINI_API_KEY" in result.report
    result = _build(tmp_path, root, llm=True, provider="claude", **_status_kwargs())
    assert result.exit_code == 2 and "claude" in result.report
    result = _build(tmp_path, root, llm=True, provider="groq", reverse=True, **_status_kwargs())
    assert result.exit_code == 2 and "GROQ_API_KEY" in result.report
    result = _build(tmp_path, root, llm=True, provider="nvidia", **_status_kwargs())
    assert result.exit_code == 2 and "NVIDIA_API_KEY" in result.report


def test_accepts_verdicts_cached_by_a_groq_model(tmp_path):
    from tools.extract import load_sources
    from tools.llm import GROQ_MODELS, factsheet_hash, part_cache_key
    from tools.parts import extract_parts, merge_parts
    root = _status_tree(tmp_path)
    docs, _ = load_sources(root)
    rows = merge_parts([p for d in docs for p in extract_parts(d)])
    bullet = next(r for r in rows if r.section == "exp_bullet")
    JsonlCache(tmp_path / "c.jsonl").put(
        part_cache_key(bullet, factsheet_hash(mini_profile()), GROQ_MODELS[0]),
        {"facts": ["dell.docs"], "keywords": [], "problem": "none", "claim": "docs", "note": ""})
    result = _build(tmp_path, root, **_status_kwargs())
    status = {r.section: r.status for r in result.rows}
    assert status["exp_bullet"] != "unreviewed"


def test_main_reads_and_writes_the_database(tmp_path, db, capsys):
    from backend import store
    from tools.build_components import main
    store.add_profile_version(mini_profile())
    store.put_doc("keywords", _status_kwargs()["keywords_data"])
    store.put_doc("status_overrides", _status_kwargs()["overrides"])
    root = _status_tree(tmp_path)
    assert main(["--root", str(root), "--env-file", str(tmp_path / "missing.env")]) == 0
    parts = {r["section"]: r for r in store.load_parts()}
    assert parts["title"]["status"] == "embellished"
    assert [d["keyword"] for d in store.load_index()] == ["Documentation"]
    assert store.get_doc("built_at") and "Status:" in capsys.readouterr().out
    assert store.data().rows == store.load_parts()  # the build bumped the revision: the cache reloaded
