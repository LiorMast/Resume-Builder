import csv

from tests.docx_fixture import make_docx
from tools.build_components import CSV_COLUMNS, main, write_csv
from tools.parts import Row


def test_write_csv_roundtrip(tmp_path):
    row = Row(part_id="EXB-dell-1234abcd", section="exp_bullet", entity="dell", group_heading="תמיכה",
              label="Docs", text="שורה ראשונה\nsecond line; with a semicolon", lang="he", uses=2,
              sources=["QA & Testing/a.docx", "Cyber Security/b.docx"], tracks=["cyber", "qa"],
              first_seen="2026-08-01", last_seen="2026-09-01", keywords=("Documentation", "Linux"))
    path = tmp_path / "parts.csv"
    write_csv([row], path)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, encoding="utf-8-sig", newline="") as f:
        got = list(csv.DictReader(f))
    assert list(got[0].keys()) == CSV_COLUMNS
    assert got[0]["text"] == "שורה ראשונה\nsecond line; with a semicolon"
    assert got[0]["keywords"] == "Documentation; Linux"
    assert got[0]["sources"] == "QA & Testing/a.docx; Cyber Security/b.docx"
    assert got[0]["uses"] == "2"


def test_main_on_fixture_tree(tmp_path):
    folder = tmp_path / "root" / "קורות חיים אוטומטי" / "QA & Testing"
    folder.mkdir(parents=True)
    make_docx(folder / "a.docx", [
        [("Lior Masturov", True)], [("QA Engineer", False)], [("✉️ x@y.com | 📞 0500000000", False)],
        [("EXECUTIVE SUMMARY", True)], [("Software engineer.", False)],
        [("PROFESSIONAL EXPERIENCE", True)],
        [("2019-2020 | Technical Support Specialist | Dell Technologies", True)],
        [("• Documentation:", True), (" Documented known issues.", False)],
        [("EDUCATION & CERTIFICATIONS", True)], [("Ruppin Academic Center (2022-2025)", True)],
    ], modified="2026-08-17")
    out = tmp_path / "out"
    assert main(["--root", str(tmp_path / "root"), "--out", str(out), "--profile", str(tmp_path / "none.json")]) == 0
    with open(out / "resume_parts.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert {r["section"] for r in rows} == {"title", "summary", "exp_header", "exp_bullet", "edu_line"}
    bullet = next(r for r in rows if r["section"] == "exp_bullet")
    assert (bullet["entity"], bullet["label"], bullet["text"]) == ("dell", "Documentation", "Documented known issues.")


def test_main_writes_keywords_and_index(tmp_path):
    import json
    folder = tmp_path / "root" / "קורות חיים אוטומטי" / "QA & Testing"
    folder.mkdir(parents=True)
    make_docx(folder / "a.docx", [
        [("Lior Masturov", True)], [("QA Engineer", False)],
        [("PROFESSIONAL EXPERIENCE", True)],
        [("2019-2020 | Technical Support Specialist | Dell Technologies", True)],
        [("• Deployment:", True), (" Deployed patches across Windows and Linux.", False)],
        [("EDUCATION & CERTIFICATIONS", True)], [("Ruppin Academic Center (2022-2025)", True)],
        [("SKILLS SUMMARY", True)], [("Systems:", True), (" Linux | Windows | Teamwork", False)],
    ], modified="2026-08-17")
    out = tmp_path / "out"
    out.mkdir()
    (out / "keywords.json").write_text(json.dumps({
        "Linux": {"category": "Systems & Networking", "aliases": ["Linux"]},
        "Windows": {"category": "Systems & Networking", "aliases": ["Windows"]},
    }), encoding="utf-8")
    assert main(["--root", str(tmp_path / "root"), "--out", str(out), "--profile", str(tmp_path / "none.json")]) == 0
    with open(out / "resume_parts.csv", encoding="utf-8-sig", newline="") as f:
        rows = {r["section"]: r for r in csv.DictReader(f)}
    assert rows["exp_bullet"]["keywords"] == "Linux; Windows"
    with open(out / "keyword_index.csv", encoding="utf-8-sig", newline="") as f:
        idx = {r["keyword"]: r for r in csv.DictReader(f)}
    assert idx["Linux"]["n_parts"] == "2" and idx["Windows"]["n_resumes"] == "1"


def _status_fixture(tmp_path):
    import json
    from tests.profile_fixture import mini_profile
    folder = tmp_path / "root" / "קורות חיים אוטומטי" / "QA & Testing"
    folder.mkdir(parents=True)
    make_docx(folder / "a.docx", [
        [("Lior Masturov", True)], [("Senior QA Lead", False)],
        [("PROFESSIONAL EXPERIENCE", True)],
        [("2019-2020 | Technical Support Specialist | Dell Technologies", True)],
        [("• Documentation:", True), (" Documented known issues.", False)],
        [("EDUCATION & CERTIFICATIONS", True)], [("Ruppin Academic Center (2022-2025)", True)],
    ], modified="2026-08-17")
    out = tmp_path / "out"
    out.mkdir()
    (out / "keywords.json").write_text(json.dumps({"Documentation": {"category": "Duties & Domains", "aliases": ["documented"]}}))
    (out / "status_overrides.json").write_text(json.dumps({"guards": [
        {"regex": r"(?i)\b(senior|lead)\b", "sections": ["title"], "status": "embellished", "note": "seniority"}],
        "overrides": {}}))
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps(mini_profile()), encoding="utf-8")
    return ["--root", str(tmp_path / "root"), "--out", str(out), "--profile", str(profile),
            "--env-file", str(tmp_path / "missing.env")], out


def test_main_status_stage_without_llm(tmp_path, capsys):
    args, out = _status_fixture(tmp_path)
    assert main(args) == 0
    with open(out / "resume_parts.csv", encoding="utf-8-sig", newline="") as f:
        rows = {r["section"]: r for r in csv.DictReader(f)}
    assert (rows["title"]["status"], rows["title"]["status_note"]) == ("embellished", "seniority")
    assert rows["exp_bullet"]["status"] == "unreviewed"
    assert "Status:" in capsys.readouterr().out


def test_main_estimate_makes_no_calls(tmp_path, capsys):
    args, out = _status_fixture(tmp_path)
    assert main(args + ["--estimate"]) == 0
    assert "uncached parts" in capsys.readouterr().out
    assert not (out / "llm_cache.jsonl").exists()


def test_main_llm_without_credentials_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    monkeypatch.delenv("AWS_REGION", raising=False)
    args, _ = _status_fixture(tmp_path)
    assert main(args + ["--llm"]) == 2
    assert "GEMINI_API_KEY" in capsys.readouterr().out
    assert main(args + ["--llm", "--provider", "bedrock"]) == 2
    assert "AWS_BEARER_TOKEN_BEDROCK" in capsys.readouterr().out


def test_main_groq_without_key_exits_2(tmp_path, capsys):
    args, _ = _status_fixture(tmp_path)
    assert main(args + ["--llm", "--provider", "groq", "--reverse"]) == 2
    assert "GROQ_API_KEY" in capsys.readouterr().out


def test_main_nvidia_without_key_exits_2(tmp_path, capsys):
    args, _ = _status_fixture(tmp_path)
    assert main(args + ["--llm", "--provider", "nvidia"]) == 2
    assert "NVIDIA_API_KEY" in capsys.readouterr().out


def test_main_accepts_verdicts_cached_by_a_groq_model(tmp_path):
    from tools.extract import load_sources
    from tests.profile_fixture import mini_profile
    from tools.llm import GROQ_MODELS, JsonlCache, factsheet_hash, part_cache_key
    from tools.parts import extract_parts, merge_parts
    args, out = _status_fixture(tmp_path)
    docs, _ = load_sources(tmp_path / "root")
    rows = merge_parts([p for d in docs for p in extract_parts(d)])
    bullet = next(r for r in rows if r.section == "exp_bullet")
    JsonlCache(out / "llm_cache.jsonl").put(
        part_cache_key(bullet, factsheet_hash(mini_profile()), GROQ_MODELS[0]),
        {"facts": ["dell.docs"], "keywords": [], "problem": "none", "claim": "docs", "note": ""})
    assert main(args) == 0
    with open(out / "resume_parts.csv", encoding="utf-8-sig", newline="") as f:
        status = {r["section"]: r["status"] for r in csv.DictReader(f)}
    assert status["exp_bullet"] != "unreviewed"
