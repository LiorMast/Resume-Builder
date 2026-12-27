import io
import zipfile
from pathlib import Path

from tests.fake_llm import FakeClient
from tests.profile_fixture import mini_profile
from tools.generate import backed_keywords, generate_resume, to_docx, to_markdown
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
    user = client.calls[0]["user"]
    assert "Patched Linux servers." in user and "Worked with SAP." not in user and "Test Person" not in user
    assert write_summary(client, _profile(), ["Linux"], cache) == ("Tailored summary.", {})  # cached, no 2nd call
    assert len(client.calls) == 1


# ---------------------------------------------------------------- editing
from tools.generate import SUMMARY_SLOT, alternatives, apply_edits, resume_slots  # noqa: E402

OTHER = _row("EXB-9", "Configured Linux and SQL servers for students.", entity="ruppin_ta", kws=["Linux", "SQL"])


def test_entries_and_slots_carry_entity():
    r = generate_resume("Linux admin", _profile(), ROWS, KWS)
    job = r["sections"][0]["entries"][0]
    assert job["entity"] == "dell"
    slots = resume_slots(r)
    assert slots[0]["slot"] == SUMMARY_SLOT and slots[1]["slot"] == "dell|part:EXB-1"
    assert all(s["entity"] == "dell" for s in slots[1:])


def test_apply_edits_swaps_bullet_and_summary_and_rescores():
    r = generate_resume("Linux and SQL", _profile(), ROWS, KWS)
    assert "SQL" in r["gaps"]
    edits = {"dell|part:EXB-1": {"label": "Ops", "text": "Ran SQL backups on Linux.", "source": "edited",
                                 "status": "edited"},
             SUMMARY_SLOT: {"text": "New summary.", "source": "llm", "status": "llm"},
             "dell|part:GONE": {"text": "ignored", "source": "edited", "status": "edited"}}
    apply_edits(r, edits, KWS)
    b = r["sections"][0]["entries"][0]["bullets"][0]
    assert (b["label"], b["text"], b["status"], b["slot"]) == ("Ops", "Ran SQL backups on Linux.", "edited",
                                                                "dell|part:EXB-1")
    assert b["matched"] == ["Linux", "SQL"] and "SQL" not in r["gaps"]
    assert r["summary"]["text"] == "New summary." and r["summary"]["status"] == "llm"
    assert "*[edited]*" in to_markdown(r, mark_unverified=True) and "[edited]" not in to_markdown(r)


def test_apply_edits_does_not_repeat_a_swapped_in_part():
    r = generate_resume("Linux admin", _profile(), ROWS, KWS)
    bullets = r["sections"][0]["entries"][0]["bullets"]
    second = bullets[1]
    apply_edits(r, {bullets[0]["slot"]: {"text": second["text"], "source": second["source"],
                                         "status": "verified"}}, KWS)
    sources = [b["source"] for b in r["sections"][0]["entries"][0]["bullets"]]
    assert sources.count(second["source"]) == 1 and len(sources) == len(bullets) - 1


def test_alternatives_same_entity_first_and_skip_used():
    r = generate_resume("Linux SQL", _profile(), ROWS + [OTHER], KWS)
    slot = r["sections"][0]["entries"][0]["bullets"][0]["slot"]
    same, other = alternatives(r, slot, ROWS + [OTHER], _profile(), KWS, statuses={"verified", "unreviewed"})
    used = {s["item"]["source"] for s in resume_slots(r)}
    assert same and not used & {a["source"] for a in same + other}
    assert all(a["entity"] == "dell" for a in same)
    assert [a["source"] for a in other] == ["part:EXB-9"] and other[0]["matched"] == ["Linux", "SQL"]
    # embellished parts are never offered unless their status is allowed
    assert "part:EXB-3" not in {a["source"] for a in same}
    assert [len(a["matched"]) for a in same] == sorted((len(a["matched"]) for a in same), reverse=True)


def test_alternatives_for_summary():
    summary_row = _row("SUM-1", "Linux support engineer.", section="summary", entity="", kws=["Linux"])
    r = generate_resume("Linux", _profile(), ROWS + [summary_row], KWS)
    assert r["summary"]["source"] == "part:SUM-1"
    same, other = alternatives(r, SUMMARY_SLOT, ROWS + [summary_row], _profile(), KWS)
    assert [a["source"] for a in same] == ["profile:basics.summary"] and other == []


from tools.generate import apply_changes  # noqa: E402


def test_apply_changes_adds_removes_then_edits():
    r = generate_resume("Linux admin", _profile(), ROWS, KWS)
    first = r["sections"][0]["entries"][0]["bullets"][0]["slot"]
    added = {"entity": "dell", "label": "", "text": "Ran SQL reports.", "source": "part:EXB-7", "status": "verified"}
    gone_entity = {**added, "entity": "not_in_resume", "source": "part:EXB-8"}
    new_slot = "dell|part:EXB-7"
    apply_changes(r, KWS, added=[added, added, gone_entity], removed=[first],
                  edits={new_slot: {"label": "", "text": "Ran SQL reports on Linux.", "source": "edited",
                                    "status": "edited"}})
    bullets = r["sections"][0]["entries"][0]["bullets"]
    assert first not in [b["slot"] for b in bullets]
    assert [b["slot"] for b in bullets].count(new_slot) == 1  # added once, the unknown entity is skipped
    b = next(b for b in bullets if b["slot"] == new_slot)
    assert b["text"] == "Ran SQL reports on Linux." and b["added"] and b["matched"] == ["Linux"]
    assert "part:EXB-8" not in to_markdown(r)


def test_apply_changes_without_changes_is_the_generated_resume():
    a = generate_resume("Linux admin", _profile(), ROWS, KWS)
    b = apply_changes(generate_resume("Linux admin", _profile(), ROWS, KWS), KWS)
    assert to_markdown(a) == to_markdown(b) and a["matched"] == b["matched"]


def test_apply_changes_removes_whole_entries_and_skill_categories():
    r = generate_resume("Linux admin", _profile(), ROWS, KWS)
    skills = next(s for s in r["sections"] if s["heading"] == "SKILLS")["entries"][0]["lines"]
    assert any(x.startswith("Languages: ") for x in skills) and len(skills) > 1
    apply_changes(r, KWS, removed=["dell", "skills:Languages"])
    assert [s["heading"] for s in r["sections"]] == ["SKILLS"]  # the experience section was left empty
    lines = r["sections"][0]["entries"][0]["lines"]
    assert lines and not any(x.startswith("Languages: ") for x in lines)
    assert "Dell" not in to_markdown(r)

    every = [f"skills:{x.split(': ')[0]}" for x in skills]
    r = apply_changes(generate_resume("Linux admin", _profile(), ROWS, KWS), KWS, removed=every)
    assert "SKILLS" not in [s["heading"] for s in r["sections"]]


# ---------------------------------------------------------------- tailoring to the feed's postings
def test_the_resume_takes_the_title_it_is_given_or_the_profiles_label():
    title_part = _row("TTL-1", "Core Backend Engineer", section="title", entity="", kws=["Backend Development"])
    r = generate_resume("Backend on Linux.", _profile(), [title_part], KWS, job_title="Senior Backend Engineer",
                        headline="Backend Engineer")
    assert r["title"] == "Backend Engineer"
    r = generate_resume("Backend on Linux.", _profile(), [title_part], KWS, job_title="Senior Backend Engineer")
    assert r["title"] == "Support Engineer"  # library titles are not used


EQUAL_ROWS = [_row("EXB-5", "Kept Linux machines running for many offices.", kws=["Linux"], uses=9),
              _row("EXB-6", "Wrote Linux deployment scripts with Docker images.", kws=["Linux", "Docker"]),
              _row("EXB-7", "Trained new colleagues about customer calls.", kws=["Docker", "Python"])]


def _sources(resume):
    return [b["source"] for b in resume["sections"][0]["entries"][0]["bullets"]]


def test_title_keywords_choose_between_equally_matching_sentences():
    plain = generate_resume("Linux", _profile(), EQUAL_ROWS, KWS)
    assert _sources(plain)[0] == "part:EXB-5"                   # used in more resumes
    r = generate_resume("Linux", _profile(), EQUAL_ROWS, KWS, title_keywords={"Docker", "Python"})
    assert _sources(r)[:2] == ["part:EXB-6", "part:EXB-5"]      # EXB-7 has two of them, but nothing the posting asks for
    assert r["wanted"] == plain["wanted"] == ["Linux"]          # and the title's own are not asked for


def test_title_keywords_choose_the_summary():
    rows = [_row("SUM-1", "Keeps Linux machines running.", section="summary", entity="", kws=["Linux"], uses=9),
            _row("SUM-2", "Builds Linux containers.", section="summary", entity="", kws=["Linux", "Docker"])]
    assert generate_resume("Linux", _profile(), rows, KWS)["summary"]["source"] == "part:SUM-1"
    assert generate_resume("Linux", _profile(), rows, KWS, title_keywords={"Docker"})["summary"]["source"] == "part:SUM-2"
    # a posting without text: the title alone chooses
    assert generate_resume("", _profile(), rows, KWS, title_keywords={"Docker"})["summary"]["source"] == "part:SUM-2"
    assert generate_resume("", _profile(), rows, KWS)["summary"]["source"] == "profile:basics.summary"


def test_job_title_keywords_count_as_wanted():
    r = generate_resume("Answer tickets.", _profile(), ROWS, KWS, job_title="Linux Support Engineer")
    assert "Linux" in r["wanted"]


def test_a_bullet_is_not_repeated_under_a_second_entry():
    p = _profile()
    p["work"].append({"id": "ta", "name": "Ruppin", "position": "Teaching Assistant", "startDate": "2024", "facts": []})
    text = "Graded student assignments on SQL queries."
    rows = [_row("EXB-a", text, entity="dell", kws=["SQL"]), _row("EXB-b", text, entity="ta", kws=["SQL"])]
    r = generate_resume("SQL", p, rows, KWS)
    texts = [b["text"] for e in r["sections"][0]["entries"] for b in e["bullets"]]
    assert texts.count(text) == 1


def test_wanted_skills_backed_by_verified_parts_are_listed():
    rows = ROWS + [_row("SKL-1", "Ownership | Communication skills", section="skills_line", entity="",
                        kws=["Ownership", "Communication Skills"]),
                   _row("SKL-2", "Teamwork", section="skills_line", entity="", status="unconfirmed", kws=["Motivation"])]
    r = generate_resume("Linux. A strong sense of ownership; highly motivated.", _profile(), rows, KWS)
    md = to_markdown(r)
    assert "Soft Skills: Ownership" in md and "Communication" not in md   # only what the posting asks for
    assert "Ownership" in r["matched"] and "Motivation" in r["gaps"]       # an unconfirmed part backs nothing
    assert "Soft Skills" not in to_markdown(generate_resume("Linux", _profile(), rows, KWS))


def test_backed_keywords_follow_the_allowed_statuses():
    rows = [_row("A", "x", kws=["SQL"]), _row("B", "y", status="unreviewed", kws=["Go"])]
    assert backed_keywords(_profile(), rows) == {"Documentation", "Linux", "SQL"}
    assert "Go" in backed_keywords(_profile(), rows, {"verified", "unreviewed"})


def test_only_relevant_skill_categories_up_to_the_limit_and_languages_always():
    p = _profile()
    p["skillInventory"] += [{"name": n, "category": c, "tier": "evidenced"} for n, c in
                            (("Python", "Languages"), ("Go", "Languages"), ("SQL", "Databases"))]

    def skills(posting, **kw):
        r = generate_resume(posting, p, ROWS, KWS, **kw)
        return [x.split(":")[0] for x in next(s for s in r["sections"] if s["heading"] == "SKILLS")["entries"][0]["lines"]]

    assert skills("Linux") == ["Systems & Networking", "Languages"]            # no unasked-for categories
    assert skills("Python, Go, SQL and Linux") == ["Programming Languages", "Databases", "Systems & Networking",
                                                   "Languages"]
    assert skills("Python, Go, SQL and Linux", max_skill_categories=1) == ["Programming Languages", "Languages"]
    assert skills("Nothing we know.") == ["Languages"]                         # spoken languages are always listed


from tools.generate import add_entries, profile_entries  # noqa: E402


def _entry(eid, name, *texts, **kw):
    return {"id": eid, "name": name, "facts": [{"id": f"{eid}.fact{i}", "text": t, "status": "verified"}
                                               for i, t in enumerate(texts, 1)], **kw}


def _with_projects():
    p = _profile()
    p["projects"] = [_entry("orchid", "Orchid", "Tuned Linux kernels.", type="Course project"),
                     _entry("maple", "Maple", "Drew wireframes in a notebook.", "Interviewed twelve growers.")]
    return p


def _headings(resume):
    return [s["heading"] for s in resume["sections"]]


def _entities(resume, heading):
    return [e.get("entity") for s in resume["sections"] if s["heading"] == heading for e in s["entries"]]


def test_add_entries_puts_a_left_out_project_last_with_its_bullets():
    p = _with_projects()
    r = generate_resume("Linux admin", p, ROWS, KWS)
    assert _entities(r, "PROJECTS") == ["orchid"]
    add_entries(r, p, ROWS, KWS, ["maple", "orchid", "gone"])  # one already there, one not in the profile
    assert _entities(r, "PROJECTS") == ["orchid", "maple"]
    maple = next(s for s in r["sections"] if s["heading"] == "PROJECTS")["entries"][1]
    assert maple["title"] == "Maple"
    assert [b["slot"] for b in maple["bullets"]] == ["maple|fact:maple.fact1", "maple|fact:maple.fact2"]


def test_add_entries_does_not_repeat_a_sentence_of_the_resume():
    p = _with_projects()
    p["projects"][1]["facts"][0]["text"] = "Tuned Linux kernels."
    r = generate_resume("Linux admin", p, ROWS, KWS, max_projects=1)
    add_entries(r, p, ROWS, KWS, ["maple"])
    assert to_markdown(r).count("Tuned Linux kernels.") == 1


def test_add_entries_keeps_jobs_in_profile_order_and_sections_in_theirs():
    p = _with_projects()
    p["work"].append({**_entry("acme", "Acme", "Sold garden tools."), "position": "Clerk"})
    r = generate_resume("Linux admin", p, ROWS, KWS)
    r["sections"] = [s for s in r["sections"] if s["heading"] != "PROJECTS"]
    r["sections"][0]["entries"] = r["sections"][0]["entries"][1:]  # a saved resume without the first job
    add_entries(r, p, ROWS, KWS, ["dell", "orchid"])
    assert _entities(r, "PROFESSIONAL EXPERIENCE") == ["dell", "acme"]
    assert _headings(r) == ["PROFESSIONAL EXPERIENCE", "PROJECTS", "SKILLS"]


def test_profile_entries_say_what_the_resume_already_has():
    p = _with_projects()
    r = generate_resume("Linux admin", p, ROWS, KWS)
    slot = "dell|fact:dell.docs"
    apply_changes(r, KWS, edits={slot: {"text": "Wrote the runbook.", "source": "edited", "status": "edited"}})
    entries = {e["entity"]: e for e in profile_entries(r, p, ROWS, KWS)}
    assert list(entries) == ["dell", "orchid", "maple"]
    assert entries["dell"]["title"] == "Technical Support Specialist — Dell Technologies"
    assert (entries["dell"]["kind"], entries["dell"]["dates"]) == ("work", "2019–2020")
    assert [entries[e]["in_resume"] for e in entries] == [True, True, False]
    dell = {f["id"]: f for f in entries["dell"]["facts"]}
    assert dell["dell.docs"]["in_resume"]  # its bullet was edited, but it is still that fact's place
    assert dell["dell.linux"]["covered"] and not dell["dell.linux"]["in_resume"]  # EXB-1 says it
    assert dell["dell.linux"]["matched"] == ["Linux"] and entries["dell"]["facts"][0]["id"] == "dell.linux"
    assert dell["dell.sap"]["status"] == "unconfirmed" and not dell["dell.sap"]["covered"]
