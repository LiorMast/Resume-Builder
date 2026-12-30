"""backend/feed: board parsers, detection, the deduplicated pool, profile filters, facets, scoring, the assistant.

Every test is offline: board responses are small fixtures shaped like the real public APIs.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.feed import boards as B, detect as D, discover as DI, filters as F, pool as P, query as Q
from backend.postings import PostingError
from tools.keywords import load_keywords
from tools.pace import Pacer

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


def test_a_greenhouse_job_on_the_companys_site_is_applied_to_on_greenhouse():
    def form(url):
        listed = {"jobs": [{**GREENHOUSE["jobs"][0], "absolute_url": url}]}
        [job] = B.parse_greenhouse(listed, "acme", "Acme", NOW)
        assert job.url == url  # the posting's link stays the company's
        return job.apply_url
    assert form("https://www.acme.com/jobs/?gh_jid=101") == \
        "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=101"
    for own in ("https://boards.greenhouse.io/acme/jobs/101", "https://job-boards.eu.greenhouse.io/acme/jobs/101"):
        assert form(own) == own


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


def test_parsers_record_apply_url():
    j = fetched()
    assert j["greenhouse"].apply_url == "https://boards.greenhouse.io/acme/jobs/101"
    assert j["lever"].apply_url == "https://jobs.lever.co/beta/abc/apply"
    assert j["ashby"].apply_url == "https://jobs.ashbyhq.com/g/x1/application"
    [ashby] = B.parse_ashby({"jobs": [{"id": "y", "title": "QA", "jobUrl": "https://jobs.ashbyhq.com/g/y",
                                      "applyUrl": "https://jobs.ashbyhq.com/g/y/application?src=x"}]}, "g", "G", NOW)
    assert ashby.apply_url == "https://jobs.ashbyhq.com/g/y/application?src=x"
    hosted = {**COMEET[0], "url_comeet_hosted_page": "https://www.comeet.com/jobs/gamma/U1/dev/Q1"}
    [comeet] = B.parse_comeet([hosted], "U1:tok", "Gamma", NOW)
    assert comeet.url == "https://gamma.co/jobs/q1" and comeet.apply_url == hosted["url_comeet_hosted_page"]
    assert fetched()["comeet"].apply_url == ""  # no hosted page: found later from the posting's page


def test_comeet_location_named_as_a_website_uses_city_and_country():
    posting = {"uid": "Q2", "name": "Dev", "location": {"name": "www.final.co.il", "city": "Ramat Hasharon",
                                                         "country": "IL"}}
    [j] = B.parse_comeet([posting], "U1:tok", "Final", NOW)
    assert j.location == "Ramat Hasharon, IL" and j.country == "Israel"


def test_comeet_needs_a_token():
    with pytest.raises(ValueError):
        B.board_url("comeet", "only-uid")


LI_CARD = """<li><div class="base-card base-search-card job-search-card" data-entity-urn="urn:li:jobPosting:{id}">
<a class="base-card__full-link" href="https://il.linkedin.com/jobs/view/x-{id}?trk=y"></a>
<h3 class="base-search-card__title"> {title} </h3><h4 class="base-search-card__subtitle"><a> Delta Ltd </a></h4>
<span class="job-search-card__location"> Tel Aviv-Yafo, Israel </span>
<time class="job-search-card__listdate" datetime="2026-12-02">2 days ago</time></div></li>"""
LI_POSTING = """<html><body><h2 class="top-card-layout__title">{title}</h2>
<div class="show-more-less-html__markup"><p>Python and SQL. 3+ years. Hybrid work.</p></div></body></html>"""
LI_PAGE = B.board_url("linkedin", "1441", 0)


def li_fetch(pages: list[list[tuple[str, str]]], fail=()):
    """A fake LinkedIn: list pages of (job id, title), each job's own page, and the urls it was asked for."""
    asked = []
    served, start = {}, 0
    for cards in pages:
        served[B.board_url("linkedin", "1441", start)] = "".join(LI_CARD.format(id=i, title=t) for i, t in cards)
        start += len(cards)
    served[B.board_url("linkedin", "1441", start)] = ""
    for cards in pages:
        for i, t in cards:
            served[B.linkedin_posting_url(i)] = LI_POSTING.format(title=t)

    def fetch(url):
        asked.append(url)
        if url not in served or any(f in url for f in fail):
            raise OSError(f"429 {url}")
        return served[url]
    return fetch, asked


def test_linkedin_reads_list_pages_and_new_postings():
    fetch, asked = li_fetch([[("4001", "Backend Engineer"), ("4002", "QA Engineer")], [("4003", "Data Analyst")]])
    jobs, errors = B.fetch_all([{"ats": "linkedin", "board": "1441"}], fetch, seen=NOW)
    assert errors == {} and [j.title for j in jobs] == ["Backend Engineer", "QA Engineer", "Data Analyst"]
    j = jobs[0]
    assert j.id == "linkedin:1441:4001" and j.url == "https://www.linkedin.com/jobs/view/4001"
    assert (j.source, j.company, j.location, j.posted_at) == ("linkedin", "Delta Ltd", "Tel Aviv-Yafo, Israel",
                                                              "2026-12-02T00:00:00+00:00")
    assert "Python and SQL" in j.description and (j.work_model, j.min_years, j.city) == ("hybrid", 3, "Tel Aviv")
    assert sum("jobPosting/" in u for u in asked) == 3 and asked[0] == LI_PAGE


def test_linkedin_skips_known_postings_and_waits_on_failed_ones():
    fetch, asked = li_fetch([[("4001", "Backend Engineer"), ("4002", "QA Engineer"), ("4003", "Data Analyst")]],
                            fail=("jobPosting/4003",))
    jobs, errors = B.fetch_all([{"ats": "linkedin", "board": "1441"}], fetch, seen=NOW, known={"linkedin:1441:4001"})
    assert errors == {} and [(j.id, bool(j.description)) for j in jobs] == [("linkedin:1441:4001", False),
                                                                           ("linkedin:1441:4002", True)]
    assert B.linkedin_posting_url("4001") not in asked


def test_linkedin_relisting_keeps_the_read_description():
    fetch, _ = li_fetch([[("4001", "Backend Engineer")]])
    pool = {}
    P.merge(pool, B.fetch_all([{"ats": "linkedin", "board": "1441"}], fetch, seen=NOW)[0])
    later = NOW + timedelta(days=2)
    again, _ = B.fetch_all([{"ats": "linkedin", "board": "1441"}], fetch, seen=later, known=set(pool))
    assert P.merge(pool, again) == (0, 1)
    kept = pool["linkedin:1441:4001"]
    assert "Python and SQL" in kept.description and kept.min_years == 3 and kept.last_seen == P.iso(later)


def test_linkedin_board_is_a_company_number_with_an_optional_location():
    with pytest.raises(ValueError):
        B.board_url("linkedin", "acme")
    assert "f_C=1441&location=Israel&start=0" in LI_PAGE
    assert "location=Remote&start=20" in B.board_url("linkedin", "1441:Remote", 20)
    assert "f_C=3090%2C1065&location=Israel" in B.board_url("linkedin", "3090,1065")    # a company with several pages
    fetch, _ = li_fetch([[("4001", "Backend Engineer")]])
    jobs, errors = B.fetch_all([{"ats": "linkedin", "board": "999"}], fetch, seen=NOW)
    assert jobs == [] and "429" in errors["999"]                    # a failing first page is the company's error


def test_linkedin_reads_at_most_so_many_new_postings_per_fetch(monkeypatch):
    monkeypatch.setattr(B, "NEW_PAGES_PER_FETCH", 1)
    fetch, asked = li_fetch([[("4001", "Backend Engineer"), ("4002", "QA Engineer"), ("4003", "Data Analyst")]])
    jobs, _ = B.fetch_all([{"ats": "linkedin", "board": "1441"}], fetch, seen=NOW, known={"linkedin:1441:4003"})
    assert [j.id for j in jobs] == ["linkedin:1441:4001", "linkedin:1441:4003"]     # 4002 waits for the next fetch
    assert sum("jobPosting/" in u for u in asked) == 1


def test_linkedin_pause_stops_reading_postings_but_keeps_known_ones():
    fetch, asked = li_fetch([[("4001", "Backend Engineer"), ("4002", "QA Engineer"), ("4003", "Data Analyst")]])

    def paused(url):
        if "jobPosting/" in url:
            asked.append(url)
            raise B.RateLimited("pause")
        return fetch(url)
    jobs, errors = B.fetch_all([{"ats": "linkedin", "board": "1441"}], paused, seen=NOW, known={"linkedin:1441:4003"})
    assert errors == {} and [j.id for j in jobs] == ["linkedin:1441:4003"]
    assert asked.count(B.linkedin_posting_url("4001")) == 1 and B.linkedin_posting_url("4002") not in asked


def limited_linkedin(monkeypatch, answers: list):
    """linkedin_get against a fake clock and a fake LinkedIn that gives `answers` in turn (a status means an error)."""
    now, slept, asked = [0.0], [], []

    def sleep(s):
        slept.append(s)
        now[0] += s

    def fetch_html(url):
        asked.append(url)
        answer = answers.pop(0)
        if isinstance(answer, int):
            raise PostingError("blocked", answer)
        return answer
    monkeypatch.setattr(B, "_linkedin", Pacer(B.LINKEDIN_GAP, sleep, lambda: now[0]))
    monkeypatch.setattr(B, "fetch_html", fetch_html)
    return now, slept, asked


def test_linkedin_requests_are_spaced_and_too_many_requests_is_waited_out(monkeypatch):
    now, slept, asked = limited_linkedin(monkeypatch, ["a", 429, "b"])
    assert B.http_get(LI_PAGE) == "a" and slept == []
    assert B.http_get(LI_PAGE) == "b"
    assert slept == [B.LINKEDIN_GAP, B.LINKEDIN_BACKOFF[0]] and len(asked) == 3


def test_linkedin_still_limited_after_backing_off_pauses_every_request(monkeypatch):
    now, slept, asked = limited_linkedin(monkeypatch, [429, 999, 429, "late"])
    with pytest.raises(B.RateLimited):
        B.http_get(LI_PAGE)
    assert slept == list(B.LINKEDIN_BACKOFF) and len(asked) == 3
    with pytest.raises(B.RateLimited):                                  # in the cooldown: no request at all
        B.http_get(LI_PAGE)
    assert len(asked) == 3
    now[0] += B.LINKEDIN_COOLDOWN
    assert B.http_get(LI_PAGE) == "late"


def test_linkedin_other_errors_are_not_retried(monkeypatch):
    _, slept, asked = limited_linkedin(monkeypatch, [404])
    with pytest.raises(PostingError):
        B.http_get(LI_PAGE)
    assert slept == [] and len(asked) == 1


SF_ROW = """<tr class="data-row"><td class="colTitle" headers="hdrTitle"><span class="jobTitle hidden-phone">
<a href="/job/Petach-_-Tikva-{id}/{id}/" class="jobTitle-link">{title}</a></span>
<span class="jobLocation"> Petach-. Tikva, IL </span></td>
<td class="colDate hidden-phone" headers="hdrDate"><span class="jobDate">Dec 6, 2026
</span></td><td headers="hdrFacility"><span>#{id}</span></td>
<td headers="hdrDepartment"><span>{city}</span></td><td headers="hdrShifttype"><span>Israel</span></td></tr>"""
SF_PAGE = """<table><thead><tr><th id="hdrTitle"><a>Job Title</a></th><th id="hdrDate">Date</th>
<th id="hdrFacility">Job ID</th><th id="hdrDepartment"> City </th><th id="hdrShifttype">Country</th></tr></thead>
<tbody>{rows}</tbody></table>"""
SF_JOB = """<html><body><span class="jobdescription"><p>Manual and automation testing in Python.</p>
<ul><li>2+ years of QA</li></ul></span></body></html>"""


def test_successfactors_reads_the_country_search_and_new_job_pages():
    rows = [SF_ROW.format(id=i, title=t, city=c) for i, t, c in
            (("491", "20614 - Integrator", "Haifa"), ("492", "23032 - QA tester- HQ", "Netanya"))]
    served = {B.board_url("successfactors", "careers.quality-ai.com", 0): SF_PAGE.format(rows="".join(rows)),
              B.board_url("successfactors", "careers.quality-ai.com", 2): SF_PAGE.format(rows=""),
              "https://careers.quality-ai.com/job/Petach-_-Tikva-492/492/": SF_JOB}
    asked = []

    def fetch(url):
        asked.append(url)
        if url not in served:
            raise OSError(f"404 {url}")
        return served[url]
    company = {"ats": "successfactors", "board": "careers.quality-ai.com", "company": "Qualitest"}
    jobs, errors = B.fetch_all([company], fetch, seen=NOW, known={"successfactors:careers.quality-ai.com:491"})
    assert errors == {} and [(j.id, j.location) for j in jobs] == [
        ("successfactors:careers.quality-ai.com:491", "Haifa, Israel"),
        ("successfactors:careers.quality-ai.com:492", "Netanya, Israel")]  # the City column, not the head office
    j = jobs[1]
    assert (j.company, j.url, j.posted_at) == ("Qualitest", "https://careers.quality-ai.com/job/Petach-_-Tikva-492/492/",
                                               "2026-12-06T00:00:00+00:00")
    assert "- 2+ years of QA" in j.description and (j.min_years, j.city, j.country) == (2, "Netanya", "Israel")
    assert not any("491/" in u for u in asked)                               # a known job's page is not read again
    assert "optionsFacetsDD_country=IL&locale=en_US&startrow=0" in asked[0]


def test_successfactors_board_is_a_site_address_with_an_optional_country():
    assert B.board_url("successfactors", "careers.example.com:gb", 25) == \
        "https://careers.example.com/search/?optionsFacetsDD_country=GB&locale=en_US&startrow=25"
    for bad in ("https://careers.example.com/search", "localhost", ""):
        with pytest.raises(ValueError):
            B.board_url("successfactors", bad)


def test_failing_company_is_reported_not_raised():
    jobs, errors = B.fetch_all([*COMPANIES[:1], {"ats": "lever", "board": "nope", "company": "Nope"}], fake_fetch,
                               seen=NOW)
    assert len(jobs) == 1 and list(errors) == ["Nope"] and "404" in errors["Nope"]


def test_progress_names_the_companies_being_read():
    reports = []
    B.fetch_all(COMPANIES, fake_fetch, seen=NOW, progress=lambda *r: reports.append(r))
    assert len(reports) == 8 and reports[-1] == (4, 4, [])  # a report as each company starts and finishes
    assert {name for _, _, current in reports for name in current} == {"acme", "Beta", "Gee", "U1:tok"}
    assert [done for done, _, _ in reports] == sorted(done for done, _, _ in reports)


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


# ---------------------------------------------------------------- a pasted link's board
COMEET_PAGE = ('<script>COMPANY_DATA = {"company_uid": "08.004", "token": "804301820104824281440201008402004020", '
               '"slug": "8fig"}; POSITIONS_DATA = [{"company_name": "8fig"}]</script>')


def _no_page(url):
    raise AssertionError(f"no page should be read for {url}")


@pytest.mark.parametrize("url, ats, board, url_kept", [
    ("https://boards.greenhouse.io/acme/jobs/101", "greenhouse", "acme", "https://boards.greenhouse.io/acme"),
    ("job-boards.greenhouse.io/acme/jobs/101?gh_src=x", "greenhouse", "acme", "https://job-boards.greenhouse.io/acme"),
    ("https://jobs.lever.co/beta/abc-123/apply", "lever", "beta", "https://jobs.lever.co/beta"),
    ("https://jobs.ashbyhq.com/gee/x1", "ashby", "gee", "https://jobs.ashbyhq.com/gee"),
    ("https://jobs.smartrecruiters.com/Acme1/7443", "smartrecruiters", "Acme1", "https://jobs.smartrecruiters.com/Acme1"),
    ("https://jobs.jobvite.com/acme/job/oAbC", "jobvite", "acme", "https://jobs.jobvite.com/acme"),
    ("https://careers.example.com/job/Haifa-Engineer/1234567/", "successfactors", "careers.example.com",
     "https://careers.example.com/"),
])
def test_a_job_link_names_its_board(url, ats, board, url_kept):
    got = DI.suggest_board(url, "Acme", _no_page)
    assert (got["ats"], got["board"], got["url"], got["company"], got["check"]) == (ats, board, url_kept, "Acme", [])


def test_comeet_board_takes_its_token_and_name_from_the_job_page():
    got = DI.suggest_board("https://www.comeet.com/jobs/8fig/08.004/rd-team-lead/37.574", "", lambda url: COMEET_PAGE)
    assert got == {"ats": "comeet", "board": "08.004:804301820104824281440201008402004020", "company": "8fig",
                   "url": "https://www.comeet.com/jobs/8fig/08.004", "check": [], "key": "comeet:08.004"}
    def unreadable(url):
        raise PostingError("The page could not be loaded.")
    got = DI.suggest_board("https://www.comeet.com/jobs/8fig/08.004/rd-team-lead/37.574", "", unreadable)
    assert got["board"] == "" and got["check"] == ["company", "board"]


def test_greenhouse_job_on_a_company_site_reads_the_board_from_the_page():
    page = '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script>'
    got = DI.suggest_board("https://www.acme.com/careers?gh_jid=101", "Acme", lambda url: page)
    assert (got["ats"], got["board"]) == ("greenhouse", "acme")
    assert DI.suggest_board("https://www.acme.com/careers?gh_jid=101", "Acme", lambda url: "")["check"] == ["board"]


def test_linkedin_and_careers_sites_ask_for_what_the_link_does_not_say():
    got = DI.suggest_board("https://www.linkedin.com/jobs/view/4366514167", "Acme", _no_page)
    assert (got["ats"], got["board"], got["check"], got["key"]) == ("linkedin", "", ["board"], "company:acme")
    assert DI.suggest_board("linkedin.com/jobs/search?f_C=1441&location=Israel", "", _no_page)["board"] == "1441"
    got = DI.suggest_board("https://www.acme.co.il/careers/job/123", "", _no_page)
    assert (got["ats"], got["board"], got["check"], got["key"]) == \
        ("careers_page", "www.acme.co.il/careers/job", ["company", "board"], "site:acme.co.il")
    assert DI.suggest_board("mailto:x@y.com", "", _no_page) is None
    assert DI.suggest_board("not a link", "", _no_page) is None


def test_a_board_is_new_unless_followed_by_board_or_name_or_skipped():
    followed = [{"ats": "comeet", "board": "08.004:TOKEN", "company": "8fig"},
                {"ats": "careers_page", "board": "https://www.ibi.co.il/career/", "company": "IBI"},
                {"ats": "linkedin", "board": "1441,2000:Remote", "company": ""}]
    def new(ats, board, company=""):
        return DI.is_new({"ats": ats, "board": board, "company": company}, followed)
    assert not new("comeet", "08.004:OTHER") and not new("careers_page", "ibi.co.il/career/job")
    assert not new("linkedin", "2000") and not new("linkedin", "", "8FIG Ltd.") and not new("lever", "x", "IBI")
    assert new("lever", "beta", "Beta") and new("linkedin", "", "Gamma")
    assert not DI.is_new({"ats": "linkedin", "board": "", "company": "Gamma"}, followed, ["company:gamma"])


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
    ("At least five years of experience", [5]), ("minimum of five (5) years experience", [5]),
    ("Seven to ten years of professional experience", [7]), ("Five or more years closing deals", [5]),
    ("ניסיון של שלוש שנים לפחות", [3]), ("למעלה משלוש שנות ניסיון", [3]), ("ניסיון של כחמש שנים", [5]),
    ("ניסיון של שתי שנות פיתוח", [2]), ("at least three years in support, two years of experience in a SOC", [3, 2]),
    # not what the posting asks for
    ("best places to work for, four years in a row", []), ("Over the past seven years, we have grown", []),
    ("חברה הקיימת מזה שמונה שנים", []), ("ניסיון רב. הוקמה לפני שלוש שנים", []),
    ("At least one year remaining until graduation", []), ("At least 2 years of studies remaining", []),
])
def test_years_written_as_words(text, years):
    assert D.detect_years(text) == years


@pytest.mark.parametrize("text, years", [
    ("At least 3 years of experience", 3), ("3-5 years", 3), ("5+ yrs in Java; 2 years Go", 2),
    ("ניסיון של 4 שנים לפחות", 4), ("3+ שנות ניסיון", 3), ("1-3 שנות ניסיון", 1),
    ("1 עד 3 שנות ניסיון", 1), ("ניסיון של שנתיים לפחות", 2),
    ("ניסיון של שנה בפיתוח", 1), ("no number here", None), ("100 years of history", None),
    ("8 to 12 years of experience", 8), ("10–15+ years in transit", 10), ("12 — 15 years", 12),
    ("At least 25 years old", None), ("Must be 21 years old; 2+ years driving", 2),
    ("Earnix builds on more than 25 years of experience in AI", None), ("20+ years of sales leadership", 20),
    ("0-2 years of experience", 0), ("0–3 years", 0), ("1,000 years", None), ("1.5 years until graduation", None),
    ("החברה הקימה סייט בארץ לפני כ7 שנים", None), ("founded 2 years ago; 4 years of Java", 4),
    ("8+ overall years of experience", 8),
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
                              {"ats": "ashby", "board": "gee", "company": "Gee", "enabled": True, "url": ""}]) == \
        [{"ats": "ashby", "board": "gee", "company": "Gee", "enabled": True, "url": ""}]
    assert B.clean_companies([{"ats": "lever", "board": " beta ", "enabled": False}]) == \
        [{"ats": "lever", "board": "beta", "company": "", "enabled": False, "url": ""}]
    assert B.clean_companies([{"ats": "linkedin", "board": "1441:Remote"}]) == \
        [{"ats": "linkedin", "board": "1441:Remote", "company": "", "enabled": True, "url": ""}]
    assert B.clean_companies([{"ats": "jobvite", "board": "acme", "url": " https://acme.com/careers "},
                              {"ats": "jobvite", "board": "beta", "url": "javascript:alert(1)"}]) == \
        [{"ats": "jobvite", "board": "acme", "company": "", "enabled": True, "url": "https://acme.com/careers"},
         {"ats": "jobvite", "board": "beta", "company": "", "enabled": True, "url": ""}]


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


@pytest.mark.parametrize("written, title", [
    ("מפתח אוטומציה", "דרוש.ה מפתח.ת בדיקות אוטומציה"),   # a dot instead of a slash, and one more word
    ("בודקי תוכנה", "דרושים/ות בודקי/ות מערכות תוכנה"),   # plural
    ("תומך Help Desk", "תומכ/ת Help Desk"),               # not a final letter before the ending
    ("איש תמיכה", "איש/אשת תמיכה"),
    ("מפתח .NET", "מפתח /ת \u200e.NET ג'וניור"),          # an invisible text-direction mark
])
def test_role_titles_match_hebrew_titles_however_spelled(written, title):
    roles = {"roles": [{"name": "Role", "titles": [written]}]}
    assert F.matched_role(P.Job(id="m", source="manual", company="", title=title, url=""), roles) == "Role"


def test_role_titles_match_with_one_extra_word_inside():
    def role(title):
        return F.matched_role(P.Job(id="m", source="manual", company="", title=title, url=""), roles)
    roles = {"roles": [{"name": "Dev", "titles": ["Software Engineer", "Software Dev Engineer", "מהנדס תוכנה"]}]}
    for title in ("Software Networking Engineer", "Software R&D Engineer", "Software & Systems Engineer",
                  "Software Dev Test Engineer", "מהנדס/ת בדיקות תוכנה", "SoftwareEngineer"):
        assert role(title) == "Dev", title
    for title in ("Software Sales and Support Engineer", "Networking Engineer", "Engineer, Software"):
        assert role(title) == "", title


def test_excluded_words_still_match_exactly():
    job = P.Job(id="m", source="manual", company="", title="Software Networking Engineer", url="")
    assert F.why_hidden(job, {"exclude_title": ["Software Engineer"]}) == ""
    assert F.why_hidden(job, {"exclude_title": ["Networking Engineer"]}) == "title has “Networking Engineer”"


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


def test_new_shows_profile_matches_found_in_the_last_two_days():
    pool = _pool()
    next(j for j in pool.values() if j.source == "comeet").found_at = P.iso(NOW - timedelta(hours=F.NEW_HOURS + 1))

    def new(status):
        return [j.source for j, _ in F.feed(pool.values(), PROFILE, KEYWORDS, MINE, status, {"window": "all"}, show="new",
                                            now=NOW)]
    assert new({}) == ["greenhouse", "ashby"]               # the older comeet job and the off-profile lever job are left out
    assert new({"greenhouse:acme:101": "removed"}) == ["ashby"]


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
    ('ת"א והמרכז', ("Tel Aviv", "Gush Dan")), ("ת״א", ("Tel Aviv", "Gush Dan")), ("השרון", ("", "Sharon")),
    ("חיפה והצפון", ("Haifa", "Haifa")), ("ובתל אביב", ("Tel Aviv", "Gush Dan")), ("תא שטח", ("", "")),
])
def test_detect_place(location, place):
    assert D.detect_place(location) == place


def test_level_from_years_when_title_states_none():
    job = P.finish(P.Job(id="y", source="manual", company="", title="Software Engineer", url="",
                         description="5+ years of Java"), NOW)
    assert job.seniority == "senior"
    assert [D.level_from_years(n) for n in (None, 0, 2, 3, 4, 5)] == ["", "junior", "junior", "mid", "mid", "senior"]


@pytest.mark.parametrize("text, min_years, level", [
    ("2+ years of Python", 2, "junior"), ("ניסיון של שנתיים לפחות", 2, "junior"),
    ("5+ years as a Software Engineer. 1-2 years with LLMs", 1, "senior"),
    ("ניסיון של 3 שנים בבדיקות. ניסיון של שנתיים ב-SQL", 2, "mid"),
])
def test_level_comes_from_the_most_years_a_posting_asks_for(text, min_years, level):
    job = P.finish(P.Job(id="y", source="manual", company="", title="Software Engineer", url="", description=text), NOW)
    assert (job.min_years, job.seniority) == (min_years, level)


@pytest.mark.parametrize("title, years, level", [
    ("AI Storage Software Architect", 0, "junior"), ("ארכיטקט/ית תוכנה", 0, "junior"),
    ("Software Architect", None, "lead"), ("Software Architect", 3, "lead"), ("Software Architect", 1, "lead"),
    ("Senior Software Architect", 0, "lead"), ("Lead Architect", 0, "lead"),
    ("Senior Test Engineer", 0, "senior"),  # "0+ years with a PhD"
    ("Software Engineer", 0, "junior"), ("Software Engineer", None, ""),
])
def test_an_architect_asked_for_no_years_is_not_a_lead(title, years, level):
    assert D.detect_level(title, years) == level


def test_a_job_for_zero_years_is_junior_when_it_joins_the_feed():
    job = P.finish(P.Job(id="a", source="manual", company="", title="AI Storage Software Architect", url="",
                         description="- 0-2 years of experience in software development"), NOW)
    assert (job.min_years, job.seniority) == (0, "junior")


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
    from tools.titles import default_titles, parse_titles
    titles = parse_titles(default_titles())
    assert "SDET" in F.suggest_titles("Junior QA Automation Engineer", titles)
    assert "פולסטאק" in F.suggest_titles("Junior Full-Stack Developer", titles)
    assert F.suggest_titles("Astronaut", titles) == ["Astronaut"]


def test_parse_time_falls_back_to_leading_date():
    assert P.parse_time("2026-11-24IST09:39") == datetime(2026, 11, 24, tzinfo=timezone.utc)
    assert P.parse_time("2026-13-45 nonsense") is None
    assert P.parse_time("soon") is None
