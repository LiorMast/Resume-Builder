"""backend/feed/boards.py: the careers-site readers (SmartRecruiters, Jobvite, Radancy, a page of job links, and the
sites whose own job feed is read). Every test is offline: responses are small fixtures shaped like the real sites."""
import json
from datetime import datetime, timezone

import pytest

from backend.feed import boards as B
from tools.pace import Pacer

NOW = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
TEXT = "<p>Python and SQL. 3+ years of experience. Hybrid work.</p>"


def serve(pages: dict):
    """A fake fetch serving `pages` ({url: response}); it records what was asked."""
    asked = []

    def fetch(url):
        asked.append(url)
        if url not in pages:
            raise OSError(f"404 {url}")
        return pages[url]
    return fetch, asked


def fetch_one(company: dict, pages: dict, known=frozenset()):
    fetch, asked = serve(pages)
    jobs, errors = B.fetch_all([company], fetch, seen=NOW, known=set(known))
    assert errors == {}
    return jobs, asked


# ---------------------------------------------------------------- SmartRecruiters
SR_LIST = {"content": [
    {"id": "7001", "name": "QA Engineer", "releasedDate": "2026-12-03T11:44:34.508Z",
     "location": {"city": "Tel Aviv-Yafo", "country": "il", "fullLocation": "Tel Aviv-Yafo, Tel Aviv District, Israel"}},
    {"id": "7002", "name": "Data Analyst", "releasedDate": "2026-12-01T08:00:00Z",
     "location": {"city": "Haifa", "country": "il"}}]}
SR_AD = {"jobAd": {"sections": {
    "companyDescription": {"title": "Company Description", "text": "<p>We are big.</p>"},
    "jobDescription": {"title": "Job Description", "text": TEXT},
    "qualifications": {"title": "Qualifications", "text": "<ul><li>Linux</li></ul>"}}}}
SR = "https://api.smartrecruiters.com/v1/companies/Acme2"


def test_smartrecruiters_lists_one_country_and_reads_new_job_ads():
    pages = {B.board_url("smartrecruiters", "Acme2"): SR_LIST, B.board_url("smartrecruiters", "Acme2", 2): {"content": []},
             f"{SR}/postings/7001": SR_AD}
    jobs, asked = fetch_one({"ats": "smartrecruiters", "board": "Acme2", "company": "Acme"}, pages,
                            known={"smartrecruiters:Acme2:7002"})
    assert [(j.id, j.city) for j in jobs] == [("smartrecruiters:Acme2:7001", "Tel Aviv"), ("smartrecruiters:Acme2:7002", "Haifa")]
    j = jobs[0]
    assert (j.company, j.url, j.posted_at) == ("Acme", "https://jobs.smartrecruiters.com/Acme2/7001",
                                               "2026-12-03T11:44:34+00:00")
    assert "Job Description\nPython and SQL" in j.description and "- Linux" in j.description
    assert "We are big" not in j.description and j.min_years == 3
    assert f"{SR}/postings/7002" not in asked                             # known: its ad is not read again
    assert "country=il&limit=100&offset=0" in asked[0]
    assert "country=gb" in B.board_url("smartrecruiters", "Acme2:GB")
    with pytest.raises(ValueError):
        B.board_url("smartrecruiters", "acme/../x")


# ---------------------------------------------------------------- Workday
WD = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers"
WD_FACETS = {"total": 50, "jobPostings": [], "facets": [
    {"facetParameter": "jobFamilyGroup", "values": [{"descriptor": "Israel Ops", "id": "f1"}]},
    {"facetParameter": "locationMainGroup", "values": [{"facetParameter": "locations", "values": [
        {"descriptor": "Israel - Haifa", "id": "c1"}]}]},
    {"facetParameter": "Country", "values": [{"descriptor": "Germany", "id": "de"}, {"descriptor": "Israel", "id": "il"}]}]}
WD_PAGE = {"total": 2, "jobPostings": [
    {"title": "Data Engineer", "externalPath": "/job/Israel---Tel-Aviv/Data-Engineer_JR101", "locationsText": "Israel - Tel Aviv"},
    {"title": "QA Lead", "externalPath": "/job/Israel---Haifa/QA-Lead_JR102", "locationsText": "Israel - Haifa"}]}
WD_JOB = {"jobPostingInfo": {"title": "Data Engineer", "jobDescription": TEXT, "location": "Israel - Tel Aviv",
                             "startDate": "2026-12-01"}}


def serve_workday(posts: dict, gets: dict):
    """A fake fetch for Workday: POSTs answered by (offset, applied facets), GETs by address."""
    asked = []

    def fetch(url, body=None):
        asked.append((url, body))
        if body is None:
            return gets[url]
        assert url == f"{WD}/jobs"
        return posts[(body["offset"], json.dumps(body["appliedFacets"], sort_keys=True))]
    return fetch, asked


def test_workday_finds_the_country_facet_and_reads_new_jobs():
    # Workday repeats its last page past the end: reading stops at its total, not at an empty page
    posts = {(0, "{}"): WD_FACETS, (0, '{"Country": ["il"]}'): WD_PAGE, (20, '{"Country": ["il"]}'): WD_PAGE}
    fetch, asked = serve_workday(posts, {f"{WD}/job/Israel---Tel-Aviv/Data-Engineer_JR101": WD_JOB})
    jobs, errors = B.fetch_all([{"ats": "workday", "board": "acme.wd5.myworkdayjobs.com/Careers", "company": "Acme"}],
                               fetch, seen=NOW, known={"workday:acme.wd5.myworkdayjobs.com:JR102"})
    assert errors == {}
    assert [(j.id, j.city) for j in jobs] == [("workday:acme.wd5.myworkdayjobs.com:JR101", "Tel Aviv"),
                                              ("workday:acme.wd5.myworkdayjobs.com:JR102", "Haifa")]
    j = jobs[0]
    assert (j.company, j.url, j.posted_at) == (
        "Acme", "https://acme.wd5.myworkdayjobs.com/Careers/job/Israel---Tel-Aviv/Data-Engineer_JR101",
        "2026-12-01T00:00:00+00:00")
    assert "Python and SQL" in j.description and j.min_years == 3
    assert len([a for a in asked if a[1] is not None]) == 2                # facets, then one page holding all
    assert not any("QA-Lead" in url for url, _ in asked)                  # known: its page is not read again


def test_workday_without_a_country_facet_takes_every_place_naming_it():
    facets = [{"facetParameter": "jobFamilyGroup", "values": [{"descriptor": "Israel Sales", "id": "f1"}]},
              {"facetParameter": "locationMainGroup", "values": [{"facetParameter": "locations", "values": [
                  {"descriptor": "Israel, Haifa", "id": "a"}, {"descriptor": "Office - Israel - Tel Aviv", "id": "b"},
                  {"descriptor": "US, Israelville", "id": "c"}, {"descriptor": "Germany, Munich", "id": "d"}]}]}]
    assert B.workday_facet(facets, "Israel") == {"locations": ["a", "b"]}  # the facet naming it most, whole words
    assert B.workday_facet(facets, "France") is None


def test_workday_country_without_jobs_gives_none_and_bad_boards_are_refused():
    fetch, _ = serve_workday({(0, "{}"): WD_FACETS}, {})
    assert B.fetch_company({"ats": "workday", "board": "acme.wd5.myworkdayjobs.com/Careers:France"}, fetch) == []
    assert B.workday_site("https://acme.wd5.myworkdayjobs.com/en-US/Careers/:Germany")[1:] == (
        "https://acme.wd5.myworkdayjobs.com/Careers", "acme.wd5.myworkdayjobs.com", "Germany")
    for bad in ("acme.example.com/Careers", "acme.wd5.myworkdayjobs.com", "acme.wd5.myworkdayjobs.com/a/b"):
        with pytest.raises(ValueError):
            B.board_url("workday", bad)


# ---------------------------------------------------------------- Jobvite
JV_LIST = """<ul><li><a href="/acme/job/oA1?nl=1"><div class="job-item"><div class="jv-job-list-name"> QA Engineer </div>
<div class="jv-job-list-location"><span>R&amp;D</span><span> Herzliya, Israel </span></div></div></a></li>
<li><a href="/acme/job/oB2?nl=1"><div class="jv-job-list-name">Sales Lead</div>
<div class="jv-job-list-location"><span>Sales</span><span> United States </span></div></a></li></ul>"""
JV_JOB = f"<html><body><main><h2>QA Engineer</h2>{TEXT}</main></body></html>"


def test_jobvite_keeps_one_country_and_reads_its_job_pages():
    pages = {"https://jobs.jobvite.com/acme/jobs": JV_LIST, "https://jobs.jobvite.com/acme/job/oA1": JV_JOB}
    jobs, asked = fetch_one({"ats": "jobvite", "board": "acme", "company": "Acme"}, pages)
    assert [(j.id, j.title, j.location, j.city) for j in jobs] == [
        ("jobvite:acme:oA1", "QA Engineer", "Herzliya, Israel", "Herzliya")]
    assert "Python and SQL" in jobs[0].description and not any("oB2" in u for u in asked)
    jobs, _ = fetch_one({"ats": "jobvite", "board": "acme:United States"},
                        {**pages, "https://jobs.jobvite.com/acme/job/oB2": JV_JOB})
    assert [j.id for j in jobs] == ["jobvite:acme:oB2"]


# ---------------------------------------------------------------- Radancy
RD_BOARD = "jobs.acme.com/en/location/israel-jobs/1/2/2"
RD_LIST = """<section id="search-results-list"><ul><li><a href="/en/job/tel-aviv/qa-engineer/1/9001" data-job-id="9001">
<h2>QA Engineer</h2><span class="section29__result-location newLoc">Tel Aviv, Israel</span></a></li></ul></section>"""
RD_JOB = """<html><head><script type="application/ld+json">%s</script></head><body><h1>Revolutionizing</h1></body></html>""" \
    % json.dumps({"@type": "JobPosting", "title": "QA Engineer", "description": TEXT, "datePosted": "2026-12-02",
                  "jobLocation": {"address": {"addressLocality": "Tel Aviv"}}})


def test_radancy_reads_numbered_pages_and_job_posting_data():
    pages = {f"https://{RD_BOARD}/1": RD_LIST, f"https://{RD_BOARD}/2": "<ul></ul>",
             "https://jobs.acme.com/en/job/tel-aviv/qa-engineer/1/9001": RD_JOB}
    jobs, asked = fetch_one({"ats": "radancy", "board": f"https://{RD_BOARD}/", "company": "Acme"}, pages)
    assert [(j.id, j.title, j.location, j.posted_at) for j in jobs] == [
        ("radancy:jobs.acme.com:9001", "QA Engineer", "Tel Aviv, Israel", "2026-12-02T00:00:00+00:00")]
    assert "Python and SQL" in jobs[0].description and asked[:2] == [f"https://{RD_BOARD}/1", f"https://{RD_BOARD}/2"]
    with pytest.raises(ValueError):
        B.board_url("radancy", "jobs.acme.com")


# ---------------------------------------------------------------- a careers site's page of job links
CP_LIST = """<html><body><h1>Careers</h1><a href="/careers#open">Open positions</a><a href="/careers/">All</a>
<div class="card"><div><span>Backend Developer</span><span>Netanya, Israel</span></div>
  <a href="/careers/position/13">More details</a><a href="/careers/position/13#apply">Apply</a></div>
<div class="card"><h3>QA Engineer</h3><a href="https://www.acme.com/careers/position/14/">More details</a></div>
<a href="https://other.com/careers/position/15">Elsewhere</a><a href="/about">About</a></body></html>"""
CP_JOB = """<html><body><main><h1>Backend Developer</h1><p>Location: Netanya</p>{text}
<aside><h4>Other openings</h4><div><a href="/careers/position/14">QA Engineer in Haifa</a><p>Testing in Haifa</p></div></aside>
</main></body></html>"""


def test_careers_page_follows_its_own_job_links_and_drops_other_openings():
    pages = {"https://www.acme.com/careers": CP_LIST,
             "https://www.acme.com/careers/position/13": CP_JOB.format(text=TEXT),
             "https://www.acme.com/careers/position/14/": CP_JOB.format(text="<p>Manual testing.</p>")}
    jobs, _ = fetch_one({"ats": "careers_page", "board": "www.acme.com/careers", "company": "Acme"}, pages,
                        known={"careers_page:www.acme.com:position/14"})
    assert [(j.id, j.title, j.url) for j in jobs] == [
        ("careers_page:www.acme.com:position/13", "Backend Developer", "https://www.acme.com/careers/position/13"),
        ("careers_page:www.acme.com:position/14", "QA Engineer", "https://www.acme.com/careers/position/14/")]
    j = jobs[0]
    assert (j.city, j.min_years) == ("Netanya", 3) and "Python and SQL" in j.description
    assert "Haifa" not in j.description                       # the sidebar of other openings is not this job's text


def test_careers_page_board_takes_a_job_path_and_rejects_non_addresses():
    url, host, prefix = B.careers_page("www.matrix.co.il/jobs/tag/המשרות-החמות/ /jobs/משרה/")
    assert (host, prefix) == ("www.matrix.co.il", "/jobs/משרה/") and url.startswith("https://www.matrix.co.il/jobs/tag/")
    cards = B.parse_job_links('<a href="/jobs/%D7%9E%D7%A9%D7%A8%D7%94/qa-1/">QA</a><a href="/jobs/tag/x/">Tag</a>',
                              url, prefix)
    assert [(c["id"], c["title"]) for c in cards] == [("qa-1", "QA")]
    for bad in ("", "javascript:alert(1)", "localhost/careers"):
        with pytest.raises(ValueError):
            B.careers_page(bad)


# ---------------------------------------------------------------- sites read through their own job feed
ELBIT = [{"jobId": "21276", "jobTitle": "Mechanical Engineer", "openDate": "2026-12-03T01:46:00", "status": "1",
          "description": "&lt;div&gt;Design with SolidWorks. 3+ years.&lt;/div&gt;", "requirements": "", "skills": "",
          "area": "North"},
         {"jobId": "21277", "jobTitle": "Closed", "status": "0", "description": "x", "area": "Center"}]
NESS = {"getTotalCount": 1, "allOrderDetailsList": [
    {"index": "43350", "title": "ראש צוות בדיקות", "posLocation": "אזור המרכז", "lastUpdated": "29/11/2026",
     "posDescription": "דרוש/ה ראש צוות בדיקות<BR><BR>ניסיון של 3 שנים לפחות", "rakazName": "someone",
     "rakazEmail": "someone@example.com"}]}


def test_site_feeds_are_chosen_by_host_and_read_whole():
    jobs, asked = fetch_one({"ats": "careers_page", "board": "elbitsystemscareer.com", "company": "Elbit Systems"},
                            {"https://elbitsystemscareer.com/cron/jobs.json": json.dumps(ELBIT)})
    assert asked == ["https://elbitsystemscareer.com/cron/jobs.json"]
    assert [(j.id, j.url, j.region, j.country, j.min_years) for j in jobs] == [
        ("careers_page:elbitsystemscareer.com:21276", "https://elbitsystemscareer.com/job/?jid=21276", "North",
         "Israel", 3)]
    assert jobs[0].description == "Design with SolidWorks. 3+ years." and jobs[0].posted_at == "2026-12-03T01:46:00+00:00"

    jobs, _ = fetch_one({"ats": "careers_page", "board": "www.ness-tech.co.il/careers/", "company": "Ness"},
                        {"https://www.ness-tech.co.il/careers/api/Careers/GetAllItems": NESS})
    j = jobs[0]
    assert (j.id, j.url, j.region, j.posted_at, j.language) == (
        "careers_page:www.ness-tech.co.il:43350", "https://www.ness-tech.co.il/careers/job/43350", "Center",
        "2026-11-29T00:00:00+00:00", "he")
    assert "someone" not in j.description and "\n" in j.description          # recruiter not kept; <BR> breaks lines


EP_TEXT = "\xa0\n\nאנו מגייסים מהנדס/ת תוכנה.<!--\n\tעבודה במודל היברידי.\n\n\tמשרה מלאה"
ENTRYPOINT = {"summary": {"totalPositions": 2}, "featuredJobs": [{"id": "5714"}], "referralJobs": [], "departments": [
    {"name": "Software Development", "count": 1, "jobs": [
        {"id": "5714", "jobNumber": "5714", "title": "Staff Software Engineer", "location": "גוש דן",
         "Order_place": "פתח תקווה ", "type": "משרה מלאה", "postedDate": "2026-11-11T00:00:00",
         "notes_text": EP_TEXT, "contactEmail": "someone@example.com"}]},
    {"name": "Other", "count": 1, "jobs": [
        {"id": "5690", "jobNumber": "5690", "title": "מנהל/ת פרויקטים", "location": "השפלה", "Order_place": "",
         "type": "משמרות", "postedDate": "2026-11-01T00:00:00", "notes_text": "ניהול פרויקטים.",
         "contactEmail": "someone@example.com"}]}]}


def test_entrypoint_feed_lists_every_department_with_its_plain_text():
    jobs, asked = fetch_one({"ats": "careers_page", "board": "www.entrypoint.co.il/en/careers", "company": "Entrypoint"},
                            {"https://www.entrypoint.co.il/api/careers": json.dumps(ENTRYPOINT)})
    assert asked == ["https://www.entrypoint.co.il/api/careers"]
    assert [(j.id, j.url, j.location, j.city, j.region, j.employment_type) for j in jobs] == [
        ("careers_page:www.entrypoint.co.il:5714", "https://www.entrypoint.co.il/en/careers#5714", "פתח תקווה, גוש דן",
         "Petah Tikva", "Center", "full_time"),
        ("careers_page:www.entrypoint.co.il:5690", "https://www.entrypoint.co.il/en/careers#5690", "השפלה", "",
         "Shfela", "")]
    j = jobs[0]
    # Plain text, not HTML: an unclosed "<!--" in it does not hide the rest; the recruiter's email is not kept.
    assert j.description == "אנו מגייסים מהנדס/ת תוכנה.<!--\nעבודה במודל היברידי.\nמשרה מלאה"
    assert (j.company, j.posted_at, j.work_model, j.language) == (
        "Entrypoint", "2026-11-11T00:00:00+00:00", "hybrid", "he")


# ---------------------------------------------------------------- GotFriends (list pages holding each job's text)
GF_LIST = "https://www.gotfriends.co.il/jobslobby/software/graduate-with-high-honors/"
GF_CARD = """<div class="item"><a href="/jobslobby/software/graduate-with-high-honors/{href}/" class="position p-1108">
<h2 class="title">{title}</h2></a><strong class="hotornot ir">משרה חמה</strong>
<div class="item_content"><div class="inner"><section class="info meta"><dl><dd><span class="info-label">מיקום:</span>
<span class="info-data"> {place} </span></dd></dl></section>
<div class="desc"><div class="title_c">תיאור המשרה:</div>פיתוח בPython ו-React.<br />עבודה במודל היברידי.</div>
<div class="desc"><div class="title_c">דרישות המשרה:</div><p>- תואר ראשון בהצטיינות<br />- שנתיים ניסיון בפיתוח</p></div>
<div class="career_num">מס&#x27; משרה: {num}</div></div></div></div>"""


def gf_page(*cards) -> str:
    return f'<div class="careers_list jobs_list"><div class="list">{"".join(GF_CARD.format(**c) for c in cards)}</div></div>'


def test_gotfriends_reads_list_pages_until_one_repeats():
    a = {"href": "144338", "title": "Backend Developer בחברת סייבר", "place": "ת&quot;א והמרכז", "num": "144338"}
    b = {"href": "junior-developer-בחברת-סטארטפ", "title": "Junior Developer", "place": "השרון", "num": "140598"}
    page2 = gf_page(b, b)  # a page can list a job twice
    jobs, asked = fetch_one({"ats": "careers_page", "board": GF_LIST, "company": "GotFriends"},
                            {f"{GF_LIST}?page=1": gf_page(a), f"{GF_LIST}?page=2": page2,
                             f"{GF_LIST}?page=3": page2})  # past the end the site shows its last page again
    assert asked == [f"{GF_LIST}?page={n}" for n in (1, 2, 3)]
    assert [(j.id, j.url, j.city, j.region, j.language) for j in jobs] == [
        ("careers_page:www.gotfriends.co.il:144338", f"{GF_LIST}144338/", "Tel Aviv", "Gush Dan", "he"),
        ("careers_page:www.gotfriends.co.il:140598", f"{GF_LIST}junior-developer-בחברת-סטארטפ/", "", "Sharon", "he")]
    j = jobs[0]
    assert j.company == "GotFriends" and j.title == "Backend Developer בחברת סייבר" and j.location == 'ת"א והמרכז'
    assert "פיתוח בPython" in j.description and "דרישות המשרה" in j.description and "משרה חמה" not in j.description
    assert (j.work_model, j.min_years) == ("hybrid", 2)


# ---------------------------------------------------------------- AllJobs (a search's list pages, in two layouts)
AJ = "https://www.alljobs.co.il/SearchResultsGuest.aspx"
AJ_CARD = """<div id="job-box-container{num}" class="{board}"><div class="job-content-top">
<div class="job-content-top-datestatus-container"><div class="job-content-top-date">{date}</div></div>
<div class="job-content-top-title{ltr}"><div><a class="N" href="/Search/UploadSingle.aspx?JobID={num}" target="_blank">
<h2>{title}</h2></a></div><div class="T14">{company}</div></div>
<div class="job-content-top-location{ltr}"><b>Location: </b>{places}</div>
<div class="job-content-top-type{ltr}"><b>Job Type: </b>{type}</div>
<div class="job-content-top-acord"><div class="job-content-top-desc"><div>{text}</div></div>
<div class="job-content-top-desc">More jobs from this company</div></div></div></div>"""
AJ_AD = '<div id="job-box-container0" class="open-board"><a href="/Employer/HP/Default.aspx?cid=1">Join us</a></div>'


def aj_card(num, title="Junior Developer", company="Acme", places=("Haifa",), date="1 ימים", type="Full Time",
            text="Python.", ltr="-ltr", board="organic-board") -> str:
    links = "".join(f'<div><a href="{AJ}?page=1&amp;city=1">{p}</a></div>' for p in places)
    return AJ_CARD.format(num=num, title=title, company=company, date=date, type=type, text=text, ltr=ltr, board=board,
                          places=("More than one" if len(places) > 1 else "") + links)


def aj_jobs(*cards, search="freetxt=junior%20developer"):
    pages = {f"{AJ}?page=1&{search}": "".join(cards), f"{AJ}?page=2&{search}": ""}
    return fetch_one({"ats": "careers_page", "board": f"{AJ}?{search}", "company": "AllJobs"}, pages)[0]


def test_alljobs_reads_a_card_with_its_text():
    [j] = aj_jobs(aj_card(8901618, type="Full Time and Hybrid work", text="Python and SQL.<br/>2+ years of experience"))
    assert (j.id, j.url) == ("careers_page:www.alljobs.co.il:8901618",
                             "https://www.alljobs.co.il/Search/UploadSingle.aspx?JobID=8901618")
    assert (j.title, j.company, j.city, j.country) == ("Junior Developer", "Acme", "Haifa", "Israel")
    assert j.description == "Python and SQL.\n2+ years of experience"
    assert (j.employment_type, j.work_model, j.min_years, j.seniority) == ("full_time", "hybrid", 2, "junior")


def test_alljobs_reads_the_hebrew_layout_and_skips_ads():
    jobs = aj_jobs(AJ_AD, aj_card(8949623, title="מפתח /ת תוכנה ג'וניור", places=("ראש העין",), ltr="",
                                  board="open-board", text="פיתוח בסביבת ‎.NET"))
    assert [(j.title, j.location, j.language) for j in jobs] == [("מפתח /ת תוכנה ג'וניור", "ראש העין, Israel", "he")]


def test_alljobs_confidential_company_is_named_after_the_board():
    assert aj_jobs(aj_card(1, company=" חברה חסויה "))[0].company == "AllJobs"


def test_alljobs_lists_every_city_of_a_job():
    assert aj_jobs(aj_card(1, places=("Holon", "Ramat Gan")))[0].location == "Holon, Ramat Gan, Israel"


@pytest.mark.parametrize("date, posted", [
    ("לפני 21 שעות", "2026-12-05T13:00:00+00:00"),
    ("4 ימים", "2026-12-02T10:00:00+00:00"),
    ("חברת השמה / כח אדם 23/11/2026", "2026-11-23T00:00:00+00:00"),
    ("משרה בלעדית לפני 2 שעות", "2026-12-06T08:00:00+00:00"),
    ("", ""),
])
def test_alljobs_dates(date, posted):
    assert aj_jobs(aj_card(1, date=date))[0].posted_at == posted


def test_alljobs_reads_a_few_pages_of_the_search_and_keeps_a_repeated_job_once():
    search = "type=&freetxt=%D7%91%D7%95%D7%93%D7%A7%20%D7%AA%D7%95%D7%9B%D7%A0%D7%94"
    pages = {f"{AJ}?page=1&{search}": aj_card(1) + aj_card(2), f"{AJ}?page=2&{search}": aj_card(2) + aj_card(3),
             f"{AJ}?page=3&{search}": aj_card(4), f"{AJ}?page=4&{search}": aj_card(5)}
    jobs, asked = fetch_one({"ats": "careers_page", "board": f"{AJ}?page=7&{search}", "company": "AllJobs"}, pages)
    assert [j.id.rpartition(":")[2] for j in jobs] == ["1", "2", "3", "4"]
    assert asked == list(pages)[:3]                                       # the address's own page number is dropped


def test_alljobs_pages_are_read_a_few_seconds_apart(monkeypatch):
    now, slept = [0.0], []
    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds
    monkeypatch.setattr(B, "_alljobs", Pacer(B.ALLJOBS_GAP, sleep, lambda: now[0]))
    monkeypatch.setattr(B, "fetch_html", lambda url, max_bytes=0: url)
    assert [B.http_get(f"{AJ}?page={n}") for n in (1, 2)] == [f"{AJ}?page=1", f"{AJ}?page=2"]
    assert slept == [B.ALLJOBS_GAP]
    B.http_get("https://www.acme.com/careers")
    assert slept == [B.ALLJOBS_GAP]                                       # other sites do not wait


# ---------------------------------------------------------------- Amazon (its jobs in Israel, with their text)
AMAZON = [{"id": "08d7", "id_icims": "10634386", "title": "Software Engineer Intern", "city": "Haifa",
           "company_name": "Annapurna Labs Ltd.", "job_path": "/en/jobs/10634386/software-engineer-intern",
           "url_next_step": "https://account.amazon.jobs/jobs/10634386/apply", "posted_date": "December  3, 2026",
           "description": "Build tools.<br/>In a team.", "basic_qualifications": "- Python<br/>- 1+ years of experience",
           "preferred_qualifications": "- Linux"},
          {"id": "19ab", "id_icims": "10700000", "title": "Data Engineer", "city": None, "job_path": "/en/jobs/10700000/x",
           "url_next_step": None, "posted_date": "", "description": "SQL.", "basic_qualifications": None,
           "preferred_qualifications": None}]


def test_amazon_lists_its_jobs_in_israel_with_their_text():
    pages = {B.AMAZON_LIST.format(0): json.dumps({"hits": 2, "jobs": AMAZON[:1]}),
             B.AMAZON_LIST.format(100): json.dumps({"hits": 2, "jobs": AMAZON[1:]}),
             B.AMAZON_LIST.format(200): json.dumps({"hits": 2, "jobs": []})}
    jobs, asked = fetch_one({"ats": "careers_page", "board": "www.amazon.jobs", "company": "Amazon"}, pages)
    assert asked == list(pages)
    j = jobs[0]
    assert (j.id, j.url, j.apply_url) == (
        "careers_page:www.amazon.jobs:10634386", "https://www.amazon.jobs/en/jobs/10634386/software-engineer-intern",
        "https://account.amazon.jobs/jobs/10634386/apply")
    assert (j.company, j.title, j.city, j.posted_at) == ("Amazon", "Software Engineer Intern", "Haifa",
                                                         "2026-12-03T00:00:00+00:00")
    assert j.description == ("Build tools.\nIn a team.\n\nBasic qualifications\n- Python\n- 1+ years of experience"
                             "\n\nPreferred qualifications\n- Linux")
    assert (jobs[1].location, jobs[1].apply_url, jobs[1].posted_at, jobs[1].description) == ("Israel", "", "", "SQL.")


def test_amazon_job_type_is_the_one_it_states_unless_the_title_says_internship():
    stated = {**AMAZON[1], "job_schedule_type": "full-time", "description": "PhD or internship experience."}
    pages = {B.AMAZON_LIST.format(0): {"jobs": [{**AMAZON[0], "job_schedule_type": "full-time"}, stated]},
             B.AMAZON_LIST.format(100): {"jobs": []}}
    jobs, _ = fetch_one({"ats": "careers_page", "board": "www.amazon.jobs", "company": "Amazon"}, pages)
    assert [j.employment_type for j in jobs] == ["internship", "full_time"]


# ---------------------------------------------------------------- APIs behind Cloudflare's bot check
class _Answer:
    def __init__(self, status: int, data=None, challenge: bool = False):
        self.status_code, self._data = status, data
        self.headers = {"cf-mitigated": "challenge"} if challenge else {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise OSError(self.status_code)

    def json(self):
        return self._data


def test_a_challenged_api_call_is_made_again_as_chrome_makes_it(monkeypatch):
    monkeypatch.setattr(B, "_behind_cloudflare", set())
    plain, chrome = [], []
    answers = {"https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs": _Answer(429, challenge=True),
               "https://salesforce.wd12.myworkdayjobs.com/wday/cxs/salesforce/Ext/jobs": _Answer(200, {"total": 1})}
    monkeypatch.setattr(B.httpx, "request", lambda method, url, **kw: plain.append((method, url)) or answers[url])
    monkeypatch.setattr(B.curl_requests, "request", lambda method, url, **kw: chrome.append(
        (method, url, kw["json"], kw["impersonate"])) or _Answer(200, {"total": 2}))
    assert B.http_get("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs", {"offset": 0}) == {"total": 2}
    assert chrome == [("POST", "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs", {"offset": 0},
                       "chrome")]
    assert B.http_get("https://salesforce.wd12.myworkdayjobs.com/wday/cxs/salesforce/Ext/jobs") == {"total": 1}
    assert len(chrome) == 1 and len(plain) == 2                           # not challenged: answered as it was
    B.http_get("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/x")
    assert len(plain) == 2 and len(chrome) == 2                           # a host that challenged: Chrome's way at once

    monkeypatch.setattr(B.curl_requests, "request", lambda *a, **kw: _Answer(429, challenge=True))
    with pytest.raises(B.PostingError, match="Cloudflare bot check"):
        B.http_get("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs", {"offset": 0})


def test_a_careers_site_whose_job_pages_are_comeets():
    from tests.test_postings import COMEET, COMEET_JOB
    got = B.read_job_page(COMEET % json.dumps(COMEET_JOB), "https://www.comeet.com/jobs/acme/E6.001/x/CD.671", "/jobs")
    assert (got["title"], got["location"]) == ("Backend Engineer", "Tel Aviv, Israel") and "3+ years" in got["text"]
