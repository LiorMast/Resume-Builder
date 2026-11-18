from tests.docx_fixture import make_docx
from tools.extract import (Para, read_docx, split_sections, paras_from_pdf_text,
                           track_from_path, load_sources, detect_lang)

RES = "קורות חיים אוטומטי"


def test_read_docx_extracts_bold_label(tmp_path):
    p = make_docx(tmp_path / "a.docx", [
        [("SQL Systems Support:", True), (" Diagnosing issues", False)],
        [("2021-2022 | Technical Support Specialist | Rapid Image Ltd.", True)],
        {"runs": [("Mentoring new employees", False)], "numbered": True},
    ])
    paras = read_docx(p)
    assert paras[0].label == "SQL Systems Support"
    assert paras[0].bold is False
    assert paras[0].text == "SQL Systems Support: Diagnosing issues"
    assert paras[1].bold is True and paras[1].label is None
    assert paras[2].text == "• Mentoring new employees"


def _p(*texts):
    return [Para(t) for t in texts]


def test_split_sections_english():
    s = split_sections(_p("Lior Masturov", "QA Engineer", "x@y.com | 📞 1", "  EXECUTIVE SUMMARY  ", "sum",
                          "PROFESSIONAL EXPERIENCE", "2021-2022 | A | B", "EDUCATION & CERTIFICATIONS", "edu",
                          "MILITARY SERVICE", "mil", "  Projects  ", "proj", "SKILLS SUMMARY", "skl"))
    assert [p.text for p in s["header"]] == ["Lior Masturov", "QA Engineer", "x@y.com | 📞 1"]
    assert [p.text for p in s["summary"]] == ["sum"]
    assert [p.text for p in s["experience"]] == ["2021-2022 | A | B"]
    assert [p.text for p in s["education"]] == ["edu"]
    assert [p.text for p in s["military"]] == ["mil"]
    assert [p.text for p in s["projects"]] == ["proj"]
    assert [p.text for p in s["skills"]] == ["skl"]


def test_split_sections_hebrew():
    s = split_sections(_p("ליאור מסטורוב", "מפתח אוטומציה", "תקציר מנהלים", "ס", "ניסיון מקצועי", "נ",
                          "השכלה והכשרות", "ה", "שירות צבאי", "ש", "פרויקטים", "פ", "סיכום מיומנויות", "מ"))
    assert [p.text for p in s["summary"]] == ["ס"]
    assert [p.text for p in s["experience"]] == ["נ"]
    assert [p.text for p in s["education"]] == ["ה"]
    assert [p.text for p in s["military"]] == ["ש"]
    assert [p.text for p in s["projects"]] == ["פ"]
    assert [p.text for p in s["skills"]] == ["מ"]


def test_split_sections_drops_instruction_page():
    s = split_sections(_p("הנחיות לעריכה ותיקונים", "ולשלוח אלינו עותק סופי ל- info@jobhub-pro.com", "בהצלחה",
                          "Lior Masturov", "DevOps Engineer", "Professional Summary", "x",
                          "Education", "e", "Academic Projects", "p", "Work Experience", "y"))
    everything = [p.text for paras in s.values() for p in paras]
    assert not any("jobhub" in t or "הנחיות" in t for t in everything)
    assert [p.text for p in s["summary"]] == ["x"]
    assert [p.text for p in s["experience"]] == ["y"]
    assert [p.text for p in s["projects"]] == ["p"]
    assert [p.text for p in s["education"]] == ["e"]


def test_paras_from_pdf_text():
    text = ("PROFESSIONAL EXPERIENCE\n"
            "2021-2022 | Technical Support Specialist | Rapid Image Ltd.\n"
            "Technical Troubleshooting\n"
            "• SQL Systems Support: Diagnosing and resolving technical issues in SQL-based\n"
            "information systems.\n")
    paras = paras_from_pdf_text(text)
    assert [p.text for p in paras] == [
        "PROFESSIONAL EXPERIENCE",
        "2021-2022 | Technical Support Specialist | Rapid Image Ltd.",
        "Technical Troubleshooting",
        "• SQL Systems Support: Diagnosing and resolving technical issues in SQL-based information systems.",
    ]
    assert paras[2].bold is True
    assert paras[3].label == "SQL Systems Support"


def test_track_from_path():
    assert track_from_path(f"reference material/{RES}/QA & Testing/a.docx") == "qa"
    assert track_from_path(f"reference material/{RES}/QA & Test Automation/a.docx") == "qa"
    assert track_from_path(f"reference material/{RES}/IT & Technical Support/a.docx") == "it_support"
    assert track_from_path(f"reference material/{RES}/Lior_Masturov_CV_.pdf") == "general"


def test_load_sources_skips_lock_and_duplicate_pdf(tmp_path):
    folder = tmp_path / RES / "QA & Testing"
    folder.mkdir(parents=True)
    make_docx(folder / "a.docx", [[("Lior Masturov", True)]], modified="2026-08-17")
    (folder / "a.pdf").write_bytes(b"not a real pdf - must never be opened")
    (folder / "~$a.docx").write_bytes(b"lock")
    (folder / "a.docx:Zone.Identifier").write_text("[ZoneTransfer]")
    (tmp_path / RES / "desktop.ini").write_text("[LocalizedFileNames]")
    (tmp_path / "cover letter english.txt").write_text("Dear Hiring Manager,\n\nI am a graduate.\n")
    docs, skipped = load_sources(tmp_path)
    assert sorted((d.path, d.track) for d in docs) == sorted([
        (f"{RES}/QA & Testing/a.docx", "qa"),
        ("cover letter english.txt", "cover_letter"),
    ])
    assert skipped == []
    assert next(d for d in docs if d.track == "qa").date == "2026-08-17"


def test_detect_lang():
    assert detect_lang(_p("מפתח אוטומציה", "פיתוח תוכנה ובדיקות אוטומטיות בסביבות Python")) == "he"
    assert detect_lang(_p("Software engineer with SQL experience", "סיימתי")) == "en"


def test_pdf_line_after_header_starts_new_paragraph():
    paras = paras_from_pdf_text(
        "MILITARY SERVICE\n"
        "2016-2018 | Unit 8153, Israeli Intelligence Corps | Information Systems Administrator\n"
        "Managed and documented engineering data in an engineering information system\n"
        "Provided technical support for various computing systems\n")
    assert [p.text for p in paras] == [
        "MILITARY SERVICE",
        "2016-2018 | Unit 8153, Israeli Intelligence Corps | Information Systems Administrator",
        "Managed and documented engineering data in an engineering information system "
        "Provided technical support for various computing systems",
    ]
