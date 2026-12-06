"""backend/feed: board parsers, detection, the deduplicated pool, profile filters, facets, scoring, the assistant.

Every test is offline: board responses are small fixtures shaped like the real public APIs.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.feed import boards as B, detect as D, filters as F, pool as P, query as Q
from tools.keywords import load_keywords

ROOT = Path(__file__).resolve().parent.parent
KEYWORDS = load_keywords(ROOT / "components" / "keywords.json")
NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

GREENHOUSE = {"jobs": [{
    "id": 101, "title": "Junior Backend Engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
    "location": {"name": "Tel Aviv, Israel"}, "first_published": "2026-12-03T08:00:00-05:00",
    "company_name": "Acme",
    "content": "&lt;p&gt;We use &lt;b&gt;Python&lt;/b&gt;, SQL and Docker.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;2+ years"
               " of experience&lt;/li&gt;&lt;li&gt;Hybrid model&lt;/li&gt;&lt;/ul&gt;"}]}
LEVER = [{
    "id": "abc", "text": "Senior DevOps Engineer", "hostedUrl": "https://jobs.lever.co/beta/abc",
    "categories": {"location": "Haifa", "commitment": "Full-time"}, "createdAt": 1764700000000,
    "workplaceType": "on-site", "descriptionPlain": "Kubernetes, AWS, Terraform. 5+ years.",
    "lists": [{"text": "Requirements", "content": "<li>Linux</li><li>Bash</li>"}], "additionalPlain": ""}]
ASHBY = {"jobs": [
    {"id": "x1", "title": "Full Stack Developer", "location": "Remote", "jobUrl": "https://jobs.ashbyhq.com/g/x1",
     "publishedAt": "2026-11-01T00:00:00Z", "employmentType": "Contract", "isRemote": True,
     "descriptionPlain": "React, TypeScript, Node.js"},
    {"id": "x2", "title": "Hidden", "isListed": False}]}
COMEET = [{
    "uid": "Q1", "name": "מפתח/ת Full Stack", "company_name": "גמא", "url_active_page": "https://gamma.co/jobs/q1",
    "location": {"name": "ירושלים", "is_remote": False}, "time_updated": "2026-12-04T06:00:00Z",
    "workplace_type": "Hybrid", "employment_type": "Full-time", "experience_level": "Entry-level",
    "details": [{"name": "Description", "value": "<p>פיתוח ב-React ו-Python, ניסיון של שנתיים לפחות</p>"}]}]

RESPONSES = {
    B.board_url("greenhouse", "acme"): GREENHOUSE,
    B.board_url("lever", "beta"): LEVER,
    B.board_url("ashby", "gee"): ASHBY,
    B.board_url("comeet", "U1:tok"): COMEET,
}
COMPANIES = [{"ats": "greenhouse", "board": "acme"}, {"ats": "lever", "board": "beta", "company": "Beta"},
             {"ats": "ashby", "board": "gee", "company": "Gee"}, {"ats": "comeet", "board": "U1:tok"}]


def fake_fetch(url):
    if url not in RESPONSES:
        raise OSError(f"404 {url}")
    return RESPONSES[url]


def fetched():
    jobs, errors = B.fetch_all(COMPANIES, fake_fetch, seen=NOW)
    assert errors == {}
    return {j.source: j for j in jobs}


# ---------------------------------------------------------------- parsers
def test_greenhouse_unescapes_html_and_reads_fields():
    j = fetched()["greenhouse"]
    assert j.id == "greenhouse:acme:101" and j.company == "Acme" and j.location == "Tel Aviv, Israel"
    assert "We use Python, SQL and Docker." in j.description and "- 2+ years" in j.description
    assert "<" not in j.description
    assert j.posted_at == "2026-12-03T13:00:00+00:00" and j.found_at == P.iso(NOW)
    assert (j.seniority, j.work_model, j.min_years, j.language) == ("junior", "hybrid", 2, "en")


def test_lever_uses_stated_workplace_and_commitment():
    j = fetched()["lever"]
    assert j.company == "Beta" and j.url.endswith("/abc")
    assert "Requirements" in j.description and "- Linux" in j.description
    assert (j.seniority, j.work_model, j.employment_type, j.min_years) == ("senior", "onsite", "full_time", 5)
    assert j.posted_at.startswith("2025-12-02")


def test_ashby_skips_unlisted_and_maps_types():
    jobs, _ = B.fetch_all([COMPANIES[2]], fake_fetch, seen=NOW)
    assert [j.title for j in jobs] == ["Full Stack Developer"]
    assert (jobs[0].work_model, jobs[0].employment_type) == ("remote", "contract")


def test_comeet_hebrew_posting():
    j = fetched()["comeet"]
    assert j.id == "comeet:U1:Q1" and j.company == "גמא" and j.location == "ירושלים"
    assert (j.language, j.seniority, j.work_model, j.employment_type) == ("he", "junior", "hybrid", "full_time")


def test_comeet_needs_a_token():
    with pytest.raises(ValueError):
        B.board_url("comeet", "only-uid")


def test_failing_company_is_reported_not_raised():
    jobs, errors = B.fetch_all([*COMPANIES[:1], {"ats": "lever", "board": "nope", "company": "Nope"}], fake_fetch,
                               seen=NOW)
    assert len(jobs) == 1 and list(errors) == ["Nope"] and "404" in errors["Nope"]


def test_disabled_companies_are_skipped():
    jobs, _ = B.fetch_all([{**COMPANIES[0], "enabled": False}], fake_fetch)
    assert jobs == []
    jobs, _ = B.fetch_all([{**COMPANIES[0], "enabled": None}], fake_fetch)
    assert len(jobs) == 1                                                   # null (blank in the GUI) means on


def test_cleaned_companies_fetch_again():
    cleaned = B.clean_companies(COMPANIES)
    assert all(c["enabled"] is True for c in cleaned)
    jobs, errors = B.fetch_all(cleaned, fake_fetch)
    assert len(jobs) == 4 and errors == {}


def test_default_companies_are_well_formed():
    from backend.feed.data import DEFAULT_COMPANIES
    listed = json.loads(DEFAULT_COMPANIES.read_text(encoding="utf-8"))
    cleaned = B.clean_companies(listed)
    assert len(cleaned) == len(listed) > 50 and all(c["company"] for c in cleaned)
    assert len({(c["ats"], c["board"]) for c in cleaned}) == len(cleaned)
    assert all(B.board_url(c["ats"], c["board"]) for c in cleaned)  # Comeet boards carry their token


# ---------------------------------------------------------------- detection
@pytest.mark.parametrize("title, level", [
    ("Junior Python Developer", "junior"), ("Software Engineer", ""), ("Sr. Backend Engineer", "senior"),
    ("Team Lead, Data", "lead"), ("Principal Engineer", "lead"), ("VP R&D", "executive"),
    ("Student Software Engineer", "student"),
    ("מפתח/ת ג'וניור", "junior"), ("מהנדס/ת תוכנה בכיר/ה", "senior"), ("Leading tech company - Developer", ""),
])
def test_detect_seniority(title, level):
    assert D.detect_seniority(title) == level


@pytest.mark.parametrize("text, years", [
    ("At least 3 years of experience", 3), ("3-5 years", 3), ("5+ yrs in Java; 2 years Go", 2),
    ("ניסיון של 4 שנים לפחות", 4), ("3+ שנות ניסיון", 3), ("ניסיון של שנתיים לפחות", 2),
    ("ניסיון של שנה בפיתוח", 1), ("no number here", None), ("100 years of history", None),
    ("8 to 12 years of experience", 8), ("10–15+ years in transit", 10), ("12 — 15 years", 12),
    ("At least 25 years old", None), ("Must be 21 years old; 2+ years driving", 2),
    ("Earnix builds on more than 25 years of experience in AI", None), ("20+ years of sales leadership", 20),
])
def test_detect_min_years(text, years):
    assert D.detect_min_years(text) == years


def test_detect_work_model_and_language():
    assert D.detect_work_model("Hybrid, 3 days from the office") == "hybrid"
    assert D.detect_work_model("עבודה מהבית") == "remote"
    assert D.detect_work_model("Tel Aviv") == ""
    assert D.detect_language("דרוש/ה מפתח/ת Python עם ניסיון ב-SQL ו-Docker בסביבת ענן") == "he"
    assert D.detect_language("Python developer, Hebrew speaker (עברית) a plus") == "en"


# ---------------------------------------------------------------- pool
def test_merge_dedupes_the_same_posting_across_boards():
    pool = {}
    base = fetched()["greenhouse"]
    twin = P.Job(id="lever:acme:9", source="lever", company="Acme Ltd.", title="Junior Backend Engineer",
                 url="https://jobs.lever.co/acme/9", location="Tel Aviv")
    assert P.merge(pool, [base, P.finish(twin, NOW)]) == (1, 1)
    assert list(pool) == [base.id]
    assert pool[base.id].also_at == [{"source": "lever", "url": twin.url, "id": twin.id}]


def test_refetch_keeps_first_found_date():
    pool = {}
    first = fetched()["lever"]
    P.merge(pool, [first])
    later = P.finish(P.Job(id=first.id, source="lever", company="Beta", title=first.title, url=first.url),
                     NOW + timedelta(days=3))
    assert P.merge(pool, [later]) == (0, 1)
    kept = pool[first.id]
    assert kept.found_at == P.iso(NOW) and kept.last_seen == P.iso(NOW + timedelta(days=3))


def test_prune_drops_stale_but_keeps_saved_and_manual():
    pool = {}
    P.merge(pool, list(fetched().values()))
    P.merge(pool, [B.manual_job("Found it myself", "Delta", seen=NOW)])
    saved = fetched()["ashby"].id
    assert P.prune(pool, NOW + timedelta(days=61), keep={saved}) == 3
    assert {j.source for j in pool.values()} == {"ashby", "manual"}


def test_clean_profile_and_companies():
    loaded = F.clean_profile({"roles": [{"name": " QA ", "titles": ["QA", "qa", " "]}, {"name": ""}, "x"],
                              "seniority": ["junior", "guru"], "locations": "Haifa", "max_years": 0, "junk": 1})
    assert loaded == {**F.DEFAULT_PROFILE, "roles": [{"name": "QA", "titles": ["QA"], "active": True}],
                      "seniority": ["junior"]}
    assert F.clean_profile({"max_years": 3})["max_years"] == 3 and F.clean_profile(None) == F.DEFAULT_PROFILE
    assert F.clean_profile({"min_years": 2})["min_years"] == 2 and F.clean_profile({"min_years": 0})["min_years"] is None
    typed = F.clean_profile({"roles": [{"name": "Dev", "titles": ["Junior Developer, Junior QA,", "junior qa"]}]})
    assert typed["roles"][0]["titles"] == ["Junior Developer", "Junior QA"]
    assert B.clean_companies([{"ats": "lever", "board": " "}, {"ats": "bogus", "board": "x"},
                              {"ats": "ashby", "board": "gee", "company": "Gee", "enabled": True}]) == \
        [{"ats": "ashby", "board": "gee", "company": "Gee", "enabled": True}]
    assert B.clean_companies([{"ats": "lever", "board": " beta ", "enabled": False}]) == \
        [{"ats": "lever", "board": "beta", "company": "", "enabled": False}]

# ---------------------------------------------------------------- filters
PROFILE = {**F.DEFAULT_PROFILE,
           "roles": [{"name": "Full stack", "titles": ["Full Stack Developer", "מפתח Full Stack"], "active": True},
                     {"name": "Backend", "titles": ["Backend Engineer"], "active": True},
                     {"name": "DevOps", "titles": ["DevOps Engineer"], "active": False}]}


def test_role_titles_match_hebrew_gender_forms_and_spacing():
    js = fetched()
    assert F.matched_role(js["comeet"], PROFILE) == "Full stack"           # מפתח/ת Full Stack
    assert F.matched_role(js["greenhouse"], PROFILE) == "Backend"
    assert F.matched_role(js["lever"], PROFILE) == ""                      # its role is switched off
    fullstack = P.Job(id="m", source="manual", company="", title="Fullstack Developer (React)", url="")
    assert F.matched_role(fullstack, PROFILE) == "Full stack"
    java = P.Job(id="m", source="manual", company="", title="JavaScript Engineer", url="")
    assert F._any_phrase(java.title, ["Java"]) == ""


def test_role_titles_match_without_level_words():
    junior = {"roles": [{"name": "Junior dev", "titles": ["Junior Software Developer", "מפתח/ת ג'וניור"]}]}
    for title in ("Software Developer", "Senior Software Developer (Python)", "Junior Software Developer", "מפתח/ת"):
        assert F.matched_role(P.Job(id="m", source="manual", company="", title=title, url=""), junior) == "Junior dev"
    lead = {"roles": [{"name": "Lead", "titles": ["Team Lead"]}]}
    assert F.matched_role(P.Job(id="m", source="manual", company="", title="Team Member", url=""), lead) == ""


def test_why_hidden_reasons():
    js = fetched()
    assert F.why_hidden(js["greenhouse"], PROFILE) == ""
    assert F.why_hidden(js["lever"], PROFILE) == "title matches no role"
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "exclude_title": ["junior"]}) == "title has “junior”"
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "exclude_text": ["docker"]}) == "text has “docker”"
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "seniority": ["senior"]}) == "seniority is junior"
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "max_years": 1}) == "asks for 2+ years"
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "min_years": 3}) == "asks for only 2 years"
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "min_years": 2, "max_years": 2}) == ""
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "languages": ["he"]}) == "language is en"
    assert F.why_hidden(js["greenhouse"], {**PROFILE, "locations": ["haifa"]}) == "location is Tel Aviv, Israel"
    assert F.why_hidden(js["ashby"], {**PROFILE, "locations": ["haifa", "remote"]}) == ""
    unknown = P.Job(id="u", source="manual", company="", title="Backend Engineer", url="")
    assert F.why_hidden(unknown, {**PROFILE, "seniority": ["junior"], "work_model": ["remote"]}) == ""
    assert F.why_hidden(js["lever"], F.DEFAULT_PROFILE) == ""             # no roles: every title passes


def test_time_window_uses_posted_then_found_date():
    js = fetched()
    assert F.in_window(js["greenhouse"], "today", NOW)
    assert not F.in_window(js["ashby"], "month", NOW)                       # posted 1 Nov
    assert F.in_window(js["ashby"], "all", NOW)


# ---------------------------------------------------------------- scoring and the feed
def test_score_is_share_of_posting_keywords_backed_by_resume():
    job = fetched()["greenhouse"]                       # Backend Development (from the title), Python, SQL, Docker
    sc = F.score_job(job, KEYWORDS, {"Python", "SQL", "Docker"}, PROFILE)
    assert sc.matched == ["Docker", "Python", "SQL"] and sc.missing == ["Backend Development"]
    assert (sc.percent, sc.tier, sc.role, sc.recommended) == (75, "high", "Backend", True)
    assert F.score_job(job, KEYWORDS, {"Python", "SQL"}, PROFILE).tier == "good"          # 50%
    assert F.score_job(job, KEYWORDS, {"Python"}, PROFILE).tier == "low"                  # 25%
    thin = P.Job(id="t", source="manual", company="", title="Developer", url="", description="Python")
    assert F.score_job(thin, KEYWORDS, {"Python"}).tier == "unknown"


def _pool():
    pool = {}
    P.merge(pool, list(fetched().values()))
    return pool


MINE = {"Python", "SQL", "Docker", "React"}


def _shown(facets=None, status=None, **kw):
    return [j.source for j, _ in F.feed(_pool().values(), PROFILE, KEYWORDS, MINE, status or {}, facets, now=NOW,
                                        **kw)]


def test_feed_filters_sorts_and_honours_state():
    shown = F.feed(_pool().values(), PROFILE, KEYWORDS, MINE, {}, {"window": "all"}, now=NOW)
    assert [(j.source, s.percent) for j, s in shown] == [("greenhouse", 75), ("comeet", 67), ("ashby", 25)]
    removed = {"greenhouse:acme:101": "removed"}
    assert "greenhouse" not in _shown({"window": "all"}, removed)
    assert _shown(status=removed, show="removed") == ["greenhouse"]
    assert _shown({"window": "all"}, sort="newest") == ["comeet", "greenhouse", "ashby"]
    assert _shown({"window": "all", "language": ["he"]}) == ["comeet"]
    assert _shown({"window": "all", "query": "kubernetes"}, show="all") == ["lever"]
    assert _shown({"window": "all"}, sort="fewest_years") == ["comeet", "greenhouse", "ashby"]


# ---------------------------------------------------------------- HireMe-style facets
@pytest.mark.parametrize("title, category", [
    ("Junior Backend Engineer", "Software Development"), ("QA Automation Engineer", "Testing & QA"),
    ("Senior DevOps Engineer", "DevOps & Infrastructure"), ("Junior Data Analyst", "Data & AI"),
    ("Embedded Software Engineer", "Hardware & Embedded"), ("דרוש/ה Data Center Technician", "IT & Support"),
    ("Technical Support Engineer", "IT & Support"), ("UX/UI Designer", "Design"), ("Product Manager", "Product"),
    ("Bookkeeper & Payroll Controller", "Finance"), ("איש/אשת מכירות שטח", "Sales & Marketing"),
    ("מפתח/ת Full Stack", "Software Development"), ("Building Technician", "Other"),
])
def test_detect_category(title, category):
    assert D.detect_category(title) == category


@pytest.mark.parametrize("location, place", [
    ("דרך מנחם בגין 150, תל אביב-יפו, Tel Aviv", ("Tel Aviv", "Gush Dan")),
    ("Petah Tikva, Center District, Israel", ("Petah Tikva", "Center")),
    ("Tel Aviv District, Israel", ("", "Gush Dan")), ("Haifa District", ("", "Haifa")),
    ("Migdal Ha-Emek", ("Migdal HaEmek", "North")), ("Beer-Sheva", ("Beer Sheva", "South")),
    ("השיזף 4, רעננה 4366411, Haifa", ("Raanana", "Sharon")), ("Remote", ("", "")),
])
def test_detect_place(location, place):
    assert D.detect_place(location) == place


def test_level_from_years_when_title_states_none():
    job = P.finish(P.Job(id="y", source="manual", company="", title="Software Engineer", url="",
                         description="5+ years of Java"), NOW)
    assert job.seniority == "senior"
    assert [D.level_from_years(n) for n in (None, 0, 1, 3, 6)] == ["", "junior", "junior", "mid", "senior"]


def test_stored_jobs_gain_derived_fields():
    old = {"id": "lever:x:1", "source": "lever", "company": "X", "title": "QA Engineer", "url": "",
           "location": "Haifa", "retired_field": 1}
    job = P.job_from_dict(old)
    assert (job.category, job.city, job.region, job.country) == ("Testing & QA", "Haifa", "Haifa", "Israel")


@pytest.mark.parametrize("location, country", [
    ("Tel Aviv, Israel", "Israel"), ("IL - Ramat Gan", "Israel"), ("ירושלים", "Israel"), ("KELA Israel", "Israel"),
    ("Center District", "Israel"), ("New York; Tel Aviv", "Israel"), ("United States - Remote", "United States"),
    ("USA / IL", "United States"), ("U.S. West", "United States"), ("Dallas, TX", "United States"),
    ("North Carolina, US", "United States"), ("Bay Area (US)", "United States"), ("Sunnyvale", "United States"),
    ("London, UK", "United Kingdom"), ("Belfast, Northern Ireland", "United Kingdom"), ("Dublin", "Ireland"),
    ("Brno, South Moravian, Czech Republic", "Czech Republic"), ("Seoul, South Korea", "South Korea"),
    ("Bengaluru, Karnataka, India; Noida", "India"), ("São Paulo, Brazil", "Brazil"), ("Remote - Brazil", "Brazil"),
    ("Canada; United States", "Canada"), ("Mexico City, Mexico", "Mexico"), ("New Mexico", "United States"),
    ("Remote", ""), ("EMEA", ""), ("", ""),
])
def test_detect_country(location, country):
    assert D.detect_country(location) == country


def test_a_foreign_location_gets_no_israeli_region():
    job = P.job_from_dict({"id": "x", "source": "lever", "company": "X", "title": "QA", "url": "",
                           "location": "Amsterdam, North Holland, Netherlands"})
    assert (job.country, job.city, job.region) == ("Netherlands", "", "")


def test_country_facet_defaults_to_israel():
    assert F.clean_facets(None)["country"] == ["Israel"] and "country" not in F.active_facets({})
    abroad = P.finish(P.Job(id="ny", source="manual", company="", title="Dev", url="", location="New York"), NOW)
    assert abroad.country == "United States"
    assert not F.passes(abroad, F.clean_facets(None), set())
    assert F.passes(abroad, F.clean_facets({"country": []}), set())
    unstated = P.finish(P.Job(id="r", source="manual", company="", title="Dev", url="", location="Remote"), NOW)
    assert F.passes(unstated, F.clean_facets(None), set())
    assert not F.passes(unstated, F.clean_facets({"keep_unknown": False}), set())


def test_facets_combine_or_within_and_across():
    assert _shown({"window": "all", "city": ["Tel Aviv", "ירושלים"]}) == ["greenhouse", "ashby"]  # ashby: no city
    assert _shown({"window": "all", "city": ["Tel Aviv"], "keep_unknown": False}) == ["greenhouse"]
    assert _shown({"window": "all", "region": ["Jerusalem"], "level": ["junior"], "keep_unknown": False}) == \
        ["comeet"]
    assert _shown({"window": "all", "category": ["Software Development"], "work_model": ["hybrid"]}) == \
        ["greenhouse", "comeet"]


def test_skills_any_or_all():
    assert _shown({"window": "all", "skills": ["Docker", "React"]}) == ["greenhouse", "comeet", "ashby"]
    assert _shown({"window": "all", "skills": ["Python", "React"], "skills_mode": "all"}) == ["comeet"]


def test_years_range_and_unknown_years():
    assert _shown({"window": "all", "years_max": 1}) == ["ashby"]                 # ashby states no years
    assert _shown({"window": "all", "years_max": 1, "keep_unknown": False}) == []
    assert _shown({"window": "all", "years_min": 2, "years_max": 2}) == ["greenhouse", "comeet", "ashby"]


def test_facet_counts_ignore_their_own_facet():
    pool = _pool()
    tags = F.tag_jobs(pool.values(), KEYWORDS)
    jobs = list(pool.values())
    counts = F.facet_counts(jobs, {"window": "all", "category": ["Software Development"], "level": ["senior"],
                                   "country": [], "keep_unknown": False}, tags)
    assert counts["level"] == {"junior": 2, "": 1}          # Software Development jobs, by level
    assert counts["category"]["DevOps & Infrastructure"] == 1   # the senior jobs, by category
    assert counts["skills"] == {}                            # no senior software job
    assert F.facet_counts(jobs, {}, tags)["source"] == {"greenhouse": 1, "lever": 1, "ashby": 1, "comeet": 1}


def test_clean_and_active_facets():
    f = F.clean_facets({"window": "nope", "city": ["Haifa", 3], "years_max": "2", "bogus": 1})
    assert f["window"] == "two_weeks" and f["city"] == ["Haifa"] and f["years_max"] is None and "bogus" not in f
    assert F.active_facets({"window": "week", "skills_mode": "all", "city": []}) == {"window": "week"}


@pytest.mark.parametrize("query, expected", [
    ("ג׳וניור בלי ניסיון, משרה מלאה", {"level": ["junior"], "job_type": ["full_time"], "years_max": 0}),
    ("junior python developer in Tel Aviv, remote, last week",
     {"level": ["junior"], "work_model": ["remote"], "window": "week", "category": ["Software Development"],
      "skills": ["Python"], "skills_mode": "any", "city": ["Tel Aviv"]}),
    ("מפתח פולסטאק בהרצליה או ברעננה, היברידי",
     {"work_model": ["hybrid"], "category": ["Software Development"], "city": ["Herzliya", "Raanana"]}),
    ("devops kubernetes aws, up to 3 years, north",
     {"years_max": 3, "category": ["DevOps & Infrastructure"], "skills": ["AWS", "DevOps", "Kubernetes"],
      "skills_mode": "all", "region": ["North"]}),
    ("react or typescript", {"category": ["Software Development"], "skills": ["React", "TypeScript"],
                             "skills_mode": "any"}),
])
def test_parse_query(query, expected):
    parsed = Q.parse_query(query, KEYWORDS)
    assert {k: sorted(v) if isinstance(v, list) else v for k, v in parsed["facets"].items()} == \
        {k: sorted(v) if isinstance(v, list) else v for k, v in expected.items()}
    assert parsed["leftover"] == []


def test_parse_query_reports_what_it_did_not_understand():
    assert Q.parse_query("astronaut jobs on mars", KEYWORDS) == {"facets": {}, "leftover": ["astronaut", "mars"]}


def test_apply_query_merges_or_starts_fresh():
    before = F.clean_facets({"work_model": ["remote"], "level": ["senior"]})
    parsed = Q.parse_query("junior", KEYWORDS)
    merged = Q.apply_query(before, parsed)
    assert merged["level"] == ["junior"] and merged["work_model"] == ["remote"]
    assert Q.apply_query(before, parsed, fresh=True)["work_model"] == []


def test_suggest_titles():
    assert "SDET" in F.suggest_titles("Junior QA Automation Engineer")
    assert "מפתח פולסטאק" in F.suggest_titles("Junior Full-Stack Developer")
    assert F.suggest_titles("Astronaut") == ["Astronaut"]
