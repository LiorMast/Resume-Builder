from tools.extract import Para, SourceDoc
from tools.parts import extract_parts, resolve_entity, norm_key, merge_parts

HEAD = [Para("Lior Masturov", bold=True), Para("QA Engineer"), Para("✉️ someone@example.com | 📞 0500000000 | 🔗 LinkedIn")]


def doc(paras, path="QA & Testing/a.docx", track="qa", date="2026-08-17", lang="en"):
    return SourceDoc(path=path, track=track, lang=lang, date=date, paras=HEAD + paras)


def by_section(parts, section):
    return [p for p in parts if p.section == section]


def test_experience_parts():
    parts = extract_parts(doc([
        Para("PROFESSIONAL EXPERIENCE", bold=True),
        Para("2021-2022 | Technical Support Specialist | Rapid Image Ltd.", bold=True),
        Para("Technical Troubleshooting", bold=True),
        Para("• SQL Systems Support: Diagnosing and resolving technical issues.", label="SQL Systems Support"),
        Para("★ Key Achievement: Graduated with honors from Ruppin Academic Center, GPA 94.69."),
    ]))
    assert [p.text for p in by_section(parts, "title")] == ["QA Engineer"]
    (hdr,) = by_section(parts, "exp_header")
    assert hdr.entity == "rapid_image"
    (grp,) = by_section(parts, "exp_group")
    assert (grp.text, grp.entity) == ("Technical Troubleshooting", "rapid_image")
    (b,) = by_section(parts, "exp_bullet")
    assert (b.label, b.text, b.group_heading, b.entity) == (
        "SQL Systems Support", "Diagnosing and resolving technical issues.", "Technical Troubleshooting", "rapid_image")
    (k,) = by_section(parts, "key_achievement")
    assert k.entity == "ruppin_bsc"


def test_jobhub_unbulleted_experience_line():
    parts = extract_parts(doc([
        Para("Work Experience"),
        Para("2019 – 2022  |  Technical Support Specialist  |  Rapid Image Ltd."),
        Para("Diagnosing and resolving technical issues in an SQL-based information system."),
    ]))
    (b,) = by_section(parts, "exp_bullet")
    assert (b.entity, b.label) == ("rapid_image", "")
    assert b.text.startswith("Diagnosing")


def test_summary_subparts_en_he():
    parts = extract_parts(doc([
        Para("EXECUTIVE SUMMARY", bold=True),
        Para("Software engineer with backend experience."),
        Para("Expertise: Backend development", label="Expertise"),
        Para("Responsibilities: Reviewing student work", label="Responsibilities"),
        Para("Achievements: Delivered a social app", label="Achievements"),
    ]))
    assert [p.text for p in by_section(parts, "summary")] == ["Software engineer with backend experience."]
    assert [p.text for p in by_section(parts, "summary_expertise")] == ["Backend development"]
    assert [p.text for p in by_section(parts, "summary_responsibilities")] == ["Reviewing student work"]
    assert [p.text for p in by_section(parts, "summary_achievements")] == ["Delivered a social app"]
    he = extract_parts(doc([Para("תקציר מנהלים"), Para("מומחיות: פיתוח אוטומציה וסקריפטים ב-Python")], lang="he"))
    (e,) = by_section(he, "summary_expertise")
    assert (e.text, e.lang, e.entity) == ("פיתוח אוטומציה וסקריפטים ב-Python", "he", "")


def test_education_coursework_and_cert():
    parts = extract_parts(doc([
        Para("EDUCATION & CERTIFICATIONS", bold=True),
        Para("Ruppin Academic Center (2022-2025)", bold=True),
        Para("• B.Sc. in Computer and Information Sciences, Software Systems Development"),
        Para("• Relevant coursework: Advanced Cloud (91) Cloud Apps (96) Operating Systems (99)"),
        Para("Professional Certifications", bold=True),
        Para("• AWS Cloud Practitioner Essentials | AWS Training and Certification | 2024"),
        Para("• Final Project - 'Migdale Or' Social Community Application for Senior Residents (Grade: 97)"),
        Para("Selected Coursework – DevOps & Infrastructure Track"),
        Para("Course"), Para("Grade"), Para("Course"), Para("Grade"),
        Para("Cloud Application Development"), Para("96"), Para("Operating Systems"), Para("99"),
        Para("Final Project: Grade 97  |  Entrepreneurship & Innovation Workshop: 90"),
    ]))
    edu = by_section(parts, "edu_line")
    assert [p.entity for p in edu] == ["ruppin_bsc", "ruppin_bsc", "migdal_or", "ruppin_bsc"]
    assert not any(p.text in ("Professional Certifications", "Course", "Grade", "96") for p in parts)
    crs = by_section(parts, "coursework")
    assert len(crs) == 2
    assert crs[1].text == "Cloud Application Development (96), Operating Systems (99)"
    assert crs[1].label == "Selected Coursework – DevOps & Infrastructure Track"
    (cert,) = by_section(parts, "cert")
    assert cert.entity == "aws_cpe"


def test_military_parts():
    parts = extract_parts(doc([
        Para("MILITARY SERVICE", bold=True),
        Para("2016-2018 | Unit 8153, Israeli Intelligence Corps | Engineering Information Systems Manager - IDF Volunteer", bold=True),
        Para("Volunteered for service on medical grounds. Managed and documented engineering data."),
    ]))
    assert [(p.section, p.entity) for p in parts if p.section.startswith("military")] == [
        ("military_header", "idf_8153"), ("military_desc", "idf_8153")]


def test_projects_attach_date_and_url():
    parts = extract_parts(doc([
        Para("  Projects  ", bold=True),
        Para("Fertility Clinic — Full stack developer"),
        Para("https://dor-lab.co.il/"),
        Para("2026"),
        Para("Microservices-based fertility clinic website built with Flask, Docker, and PostgreSQL."),
        Para("Mediterranean Towers Ltd — Full Stack Developer"),
        Para("2025-2026"),
        Para("Design & Accessibility", bold=True),
        Para("Cross-platform social app (React Native, ASP.NET Core, MS SQL Server)."),
    ]))
    proj = [(p.section, p.entity) for p in parts if p.section.startswith("project")]
    assert proj == [("project_header", "fertility_clinic"), ("project_desc", "fertility_clinic"),
                    ("project_header", "migdal_or"), ("project_desc", "migdal_or")]
    assert by_section(parts, "project_desc")[1].group_heading == "Design & Accessibility"
    assert not any(p.text in ("2026", "2025-2026", "https://dor-lab.co.il/") for p in parts)


def test_skills_and_languages():
    parts = extract_parts(doc([
        Para("SKILLS SUMMARY", bold=True),
        Para("Backend & Databases: .NET Core | C# | Python", label="Backend & Databases"),
        Para("LANGUAGES: Hebrew — Native | English — Fluent", label="LANGUAGES"),
    ]))
    (s,) = by_section(parts, "skills_line")
    assert (s.label, s.text) == ("Backend & Databases", ".NET Core | C# | Python")
    (l,) = by_section(parts, "languages")
    assert l.text == "Hebrew — Native | English — Fluent"


def test_cover_letter_parts():
    d = SourceDoc(path="cover letter english.txt", track="cover_letter", lang="en", date="2025-10-30", paras=[
        Para("Dear Hiring Manager,"), Para("I am a recent graduate holding a B.Sc."),
        Para("Thank you for your time and consideration."), Para("Sincerely,"), Para("Lior Masturov"),
        Para("phone: +972500000000\nemail: someone@example.com")])
    assert [(p.section, p.text) for p in extract_parts(d)] == [("cover_letter", "I am a recent graduate holding a B.Sc.")]


def test_resolve_entity():
    assert resolve_entity("2019-2020 | Technical Support Specialist | Dell Inc.", "experience", "") == "dell"
    assert resolve_entity("2019-2020 | מומחה תמיכה טכנית | דל טכנולוג'יס", "experience", "") == "dell"
    assert resolve_entity("Mediterranean Towers Ltd — Full Stack Developer", "projects", "") == "migdal_or"
    assert resolve_entity("2024 – 2026 | Teaching Assistant | Reichman University", "experience", "") == "reichman_ta"
    assert resolve_entity("2024-2026 | Teaching Assistant – Databases | Ruppin Academic Center", "experience", "") == "ruppin_ta"
    assert resolve_entity("2024-2026 | עוזר הוראה – מסדי נתונים | המרכז האקדמי רופין", "experience", "") == "ruppin_ta"
    assert resolve_entity("Mentoring new employees", "experience", "rapid_image") == "rapid_image"


def test_norm_key_equivalence():
    assert norm_key("", "• Assignment Grading: X.") == norm_key("Assignment grading", "X")
    assert norm_key("", "2024 – 2026 | TA") == norm_key("", "2024-2026 |  TA")


def _bullets(path, date, track, *texts):
    return extract_parts(SourceDoc(path=path, track=track, lang="en", date=date, paras=HEAD + [
        Para("PROFESSIONAL EXPERIENCE"), Para("2019-2020 | Technical Support Specialist | Dell Technologies", bold=True)]
        + [Para(t) for t in texts]))


def test_part_id_stable_when_sources_added():
    a = _bullets("QA & Testing/a.docx", "2026-08-01", "qa", "• Documented known issues.", "• Deployed patches.")
    b = _bullets("Cyber Security/b.docx", "2026-09-01", "cyber", "• Deployed patches.", "• Troubleshooting for enterprise clients.")
    ids_a = {r.text: r.part_id for r in merge_parts(a)}
    rows_ab = merge_parts(a + b)
    ids_ab = {r.text: r.part_id for r in rows_ab}
    assert all(ids_ab[t] == i for t, i in ids_a.items())
    assert all(r.part_id.startswith(("EXB-dell-", "EXH-dell-")) for r in rows_ab if r.section.startswith("exp_"))


def test_merge_aggregates():
    a = _bullets("QA & Testing/a.docx", "2026-08-01", "qa", "• Deployed patches")
    b = _bullets("Cyber Security/b.docx", "2026-09-01", "cyber", "• Deployed patches.")
    (row,) = [r for r in merge_parts(a + b) if r.section == "exp_bullet"]
    assert row.uses == 2
    assert row.sources == ["Cyber Security/b.docx", "QA & Testing/a.docx"]
    assert row.tracks == ["cyber", "qa"]
    assert (row.first_seen, row.last_seen) == ("2026-08-01", "2026-09-01")
    assert row.text == "Deployed patches."


def test_job_header_without_leading_date():
    parts = extract_parts(doc([
        Para("ניסיון מקצועי"),
        Para("| עוזר הוראה – מסדי נתונים | המרכז האקדמי רופין", bold=True),
        Para("תמיכה אקדמית והערכה", bold=True),
        Para("• בדיקת עבודות סטודנטים על תכנון מסדי נתונים ושאילתות SQL"),
    ], lang="he"))
    assert [(p.section, p.entity) for p in parts if p.section.startswith("exp_")] == [
        ("exp_header", "ruppin_ta"), ("exp_group", "ruppin_ta"), ("exp_bullet", "ruppin_ta")]


def test_programming_languages_label_is_a_skills_line():
    parts = extract_parts(doc([
        Para("SKILLS SUMMARY"),
        Para("Languages: Python | C#.NET | Java | SQL", label="Languages"),
        Para("Languages: Hebrew: Native | English: Fluent", label="Languages"),
    ]))
    assert [(p.section, p.text) for p in parts if p.section in ("skills_line", "languages")] == [
        ("skills_line", "Python | C#.NET | Java | SQL"), ("languages", "Hebrew: Native | English: Fluent")]
