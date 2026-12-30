"""Fetch open jobs from the public job-board APIs that applicant-tracking systems publish for careers pages
(Greenhouse, Lever, Ashby, Comeet, SmartRecruiters, Workday), from careers sites (Jobvite, SAP SuccessFactors, Radancy,
Amazon, or a plain list of job links), from GotFriends' job lists, AllJobs' searches and LinkedIn's job pages, as
logged-out visitors see them: no login.
Postings found elsewhere are added by hand."""
from __future__ import annotations

import hashlib
import html
import json
import re
import threading
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Callable

import httpx
from curl_cffi import requests as curl_requests
from bs4 import BeautifulSoup

from backend.feed.detect import detect_country, detect_employment, detect_work_model, find_cities, find_regions
from backend.feed.pool import Job, finish, iso, now_utc, parse_time
from backend.postings import (PostingError, behind_cloudflare, challenged, comeet_fields, fetch_html, html_to_text,
                              linkedin_posting_url, node_text, parse_jsonld, parse_linkedin, parse_posting, tidy_text)
from tools.pace import Pacer

ATS = ("greenhouse", "lever", "ashby", "comeet", "smartrecruiters", "jobvite", "successfactors", "radancy",
       "workday", "careers_page", "linkedin")
ATS_HELP = {
    "greenhouse": "board token from boards.greenhouse.io/<token>",
    "lever": "company name from jobs.lever.co/<company>",
    "ashby": "organization from jobs.ashbyhq.com/<org>",
    "comeet": "COMPANY_UID:TOKEN from the company's Comeet careers API",
    "smartrecruiters": "company ID from jobs.smartrecruiters.com/<company>; searched in Israel, add :COUNTRY_CODE "
                       "to search elsewhere (Acme:gb)",
    "jobvite": "company name from jobs.jobvite.com/<company>; jobs in Israel, add :Country for another (acme:Germany)",
    "workday": "the careers site's address (company.wd5.myworkdayjobs.com/Site); jobs in Israel, add :Country for "
               "another (company.wd5.myworkdayjobs.com/Site:Germany)",
    "radancy": "the address of the site's list of jobs in one place, without a page number "
               "(jobs.example.com/en/location/israel-jobs/1234/5678/2), for careers sites run on Radancy",
    "careers_page": "the address of a page listing the company's jobs (www.example.com/careers); job links must lie "
                    "under it, or add a space and the path they start with (www.example.com/jobs/hot/ /jobs/job/). An "
                    "AllJobs search works too: search on alljobs.co.il and copy the address of the results",
    "successfactors": "the careers site's address (careers.example.com) when it runs on SAP SuccessFactors (its job "
                      "links look like /job/<title>/<number>/); searched in Israel, add :COUNTRY_CODE to search "
                      "elsewhere (careers.example.com:GB)",
    "linkedin": "company ID, the number after f_C= in the link of the company's LinkedIn jobs (several, comma "
                "separated, when the link lists more); searched in Israel, add :Location to search elsewhere "
                "(1441:Remote)",
}


def _map(value: str, table: dict[str, str]) -> str:
    key = re.sub(r"[^a-z]", "", (value or "").lower())
    return table.get(key, "")


_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "inoffice": "onsite", "office": "onsite"}
_EMPLOYMENT_MAP = {"fulltime": "full_time", "parttime": "part_time", "contract": "contract",
                   "contractor": "contract", "freelance": "contract", "temporary": "temporary", "temp": "temporary",
                   "intern": "internship", "internship": "internship"}
_LEVEL_MAP = {"entrylevel": "junior", "junior": "junior", "student": "student", "intern": "student",
              "midlevel": "mid", "mid": "mid", "intermediate": "mid", "experienced": "mid", "senior": "senior",
              "lead": "senior", "director": "executive", "executive": "executive"}


# ---------------------------------------------------------------- source adapters
Fetch = Callable[[str], object]


# LinkedIn limits how often one address may read its pages, so every LinkedIn request (all companies together) is
# spaced out, and "too many requests" is waited out before LinkedIn is left alone for a while.
LINKEDIN_GAP = 5.0                 # seconds between LinkedIn requests
LINKEDIN_BACKOFF = (30.0, 120.0)   # waits after "too many requests" before trying again
LINKEDIN_COOLDOWN = 15 * 60.0      # then no LinkedIn requests for this long
_LIMITED = (429, 999)              # LinkedIn's "too many requests" and "request denied"
_linkedin = Pacer(LINKEDIN_GAP)


class RateLimited(Exception):
    """LinkedIn asked for a pause: no more LinkedIn requests until it is over."""


def linkedin_get(url: str) -> str:
    """A LinkedIn page, paced by LINKEDIN_GAP; "too many requests" is retried after each LINKEDIN_BACKOFF wait and
    then starts LINKEDIN_COOLDOWN, during which RateLimited is raised at once."""
    for backoff in (*LINKEDIN_BACKOFF, None):
        if not _linkedin.wait(limit=max(LINKEDIN_BACKOFF)):
            raise RateLimited("LinkedIn asked for a pause; it is read again in a few minutes")
        try:
            return fetch_html(url)
        except PostingError as e:
            if e.status not in _LIMITED:
                raise
            _linkedin.hold(backoff if backoff is not None else LINKEDIN_COOLDOWN)
    raise RateLimited("LinkedIn asked for a pause; it is read again in a few minutes")


ALLJOBS_GAP = 3.0  # seconds between AllJobs requests (all its searches together)
_alljobs = Pacer(ALLJOBS_GAP)

_API_HOSTS = ("boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com", "www.comeet.co", "api.smartrecruiters.com")
FEED_MAX_BYTES = 20_000_000  # a careers site's whole job feed can be a few MB


def _is_api(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    return host in _API_HOSTS or (host.endswith(".myworkdayjobs.com") and parts.path.startswith("/wday/cxs/"))


def http_get(url: str, body: dict | None = None, timeout: float = 20) -> object:
    """GET a board (an address board_url made): the hiring systems' APIs as JSON, LinkedIn's and AllJobs' pages paced,
    and the pages of careers sites (any host, so only public ones) as HTML. With `body`, the API is POSTed that JSON (Workday
    lists its jobs that way)."""
    host = urllib.parse.urlsplit(url).hostname
    if host == "www.linkedin.com":
        return linkedin_get(url)
    if host == "www.alljobs.co.il":
        _alljobs.wait()
    if not _is_api(url):
        return fetch_html(url, FEED_MAX_BYTES)
    method = "POST" if body is not None else "GET"
    resp = None
    if host not in behind_cloudflare:
        resp = httpx.request(method, url, json=body, timeout=timeout, follow_redirects=True,
                             headers={"User-Agent": "resume-builder-job-fetcher/1.0", "Accept": "application/json"})
    if resp is None or challenged(resp):
        behind_cloudflare.add(host)  # its next calls go the browser's way at once
        resp = _past_cloudflare(method, url, body, timeout)
        if challenged(resp):
            raise PostingError("The site blocks automatic reading (a Cloudflare bot check).", resp.status_code)
    resp.raise_for_status()
    return resp.json()


def _past_cloudflare(method: str, url: str, body: dict | None, timeout: float):
    """The request again as Chrome makes it on the wire (its TLS and HTTP/2 fingerprint, through curl_cffi): some sites
    (NVIDIA's Workday) put Cloudflare's bot check in front of a plain client's requests, but not of a browser's."""
    return curl_requests.request(method, url, json=body, timeout=timeout, impersonate="chrome",
                                 headers={"Accept": "application/json"})


def _text(markup: str) -> str:
    """Plain text from board HTML. Greenhouse sends its HTML escaped, so it is unescaped first."""
    if not markup:
        return ""
    if "&lt;" in markup and "<" not in markup:
        markup = html.unescape(markup)
    return html_to_text(markup)


_HOST = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")


def careers_page(board: str) -> tuple[str, str, str]:
    """(list page address, host, path job links start with) of a careers_page board."""
    page, _, prefix = board.strip().partition(" ")
    parts = urllib.parse.urlsplit(page if "://" in page else "https://" + page)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not _HOST.fullmatch(host):
        raise ValueError("A careers site needs the address of the page listing its jobs (www.example.com/careers)")
    prefix = urllib.parse.unquote(prefix.strip() or parts.path or "/")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, "")), host, \
        "/" + prefix.strip("/") + "/" if prefix.strip("/") else "/"


def board_url(ats: str, board: str, start: int = 0, page: int = 0) -> str:
    """The board's API address; for the boards read page by page, the list page holding jobs `start` onwards (page
    `page`, counted from 0)."""
    q = urllib.parse.quote
    if ats == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{q(board)}/jobs?content=true"
    if ats == "lever":
        return f"https://api.lever.co/v0/postings/{q(board)}?mode=json"
    if ats == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{q(board)}"
    if ats == "comeet":
        uid, _, token = board.partition(":")
        if not token:
            raise ValueError("Comeet needs COMPANY_UID:TOKEN")
        return f"https://www.comeet.co/careers-api/2.0/company/{q(uid)}/positions?token={q(token)}&details=true"
    if ats == "smartrecruiters":
        name, _, country = board.partition(":")
        if not re.fullmatch(r"[\w-]+", name):
            raise ValueError("SmartRecruiters needs the company ID (COMPANY_ID or COMPANY_ID:COUNTRY_CODE)")
        query = urllib.parse.urlencode({"country": country.strip().lower() or "il", "limit": 100, "offset": start})
        return f"https://api.smartrecruiters.com/v1/companies/{name}/postings?{query}"
    if ats == "jobvite":
        name = board.partition(":")[0]
        if not re.fullmatch(r"[\w-]+", name):
            raise ValueError("Jobvite needs the company name (COMPANY or COMPANY:Country)")
        return f"https://jobs.jobvite.com/{name}/jobs"
    if ats == "radancy":
        path = re.sub(r"^https?://", "", board.strip()).rstrip("/")
        if not _HOST.fullmatch(path.partition("/")[0].lower()) or "/" not in path:
            raise ValueError("Radancy needs the address of the site's list of jobs (jobs.example.com/en/location/...)")
        return f"https://{path}/{page + 1}"
    if ats == "workday":
        return workday_site(board)[0] + "/jobs"
    if ats == "careers_page":
        return careers_page(board)[0]
    if ats == "successfactors":
        host, _, country = board.partition(":")
        if not _HOST.fullmatch(host.lower()):
            raise ValueError("SuccessFactors needs the careers site's address (careers.example.com or "
                             "careers.example.com:COUNTRY_CODE)")
        query = urllib.parse.urlencode({"optionsFacetsDD_country": country.strip().upper() or "IL",
                                        "locale": "en_US", "startrow": start})
        return f"https://{host.lower()}/search/?{query}"
    if ats == "linkedin":
        cid, _, place = board.partition(":")
        if not re.fullmatch(r"\d+(?:,\d+)*", cid):
            raise ValueError("LinkedIn needs the company's number (COMPANY_ID or COMPANY_ID:Location)")
        query = urllib.parse.urlencode({"f_C": cid, "location": place.strip() or "Israel", "start": start})
        return f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?{query}"
    raise ValueError(f"unknown source {ats!r}; expected one of {', '.join(ATS)}")


# a job's form alone, on Greenhouse: a company that shows its Greenhouse jobs on its own site has its job page there send
# back to that site
GREENHOUSE_FORM = "https://job-boards.greenhouse.io/embed/job_app?for={board}&token={id}"


def _greenhouse_form(url: str, board: str, job_id) -> str:
    """Where a Greenhouse job is applied to: its page when that is Greenhouse's own, else its form there."""
    own = (urllib.parse.urlsplit(url).hostname or "").endswith(".greenhouse.io")
    return url if own else GREENHOUSE_FORM.format(board=board, id=job_id)


def parse_greenhouse(data, board: str, company: str, seen: datetime) -> list[Job]:
    out = []
    for j in (data or {}).get("jobs", []):
        job = Job(id=f"greenhouse:{board}:{j.get('id')}", source="greenhouse",
                  company=j.get("company_name") or company, title=(j.get("title") or "").strip(),
                  url=j.get("absolute_url") or "",
                  apply_url=_greenhouse_form(j.get("absolute_url") or "", board, j.get("id")),
                  location=((j.get("location") or {}).get("name") or "").strip(),
                  description=_text(j.get("content") or ""),
                  posted_at=iso(parse_time(j.get("first_published") or j.get("updated_at"))))
        out.append(finish(job, seen))
    return out


def parse_lever(data, board: str, company: str, seen: datetime) -> list[Job]:
    out = []
    for j in data or []:
        cats = j.get("categories") or {}
        lists = "\n\n".join(f"{s.get('text', '')}\n{_text(s.get('content', ''))}" for s in j.get("lists", []))
        desc = "\n\n".join(x for x in (j.get("descriptionPlain") or _text(j.get("description", "")), lists,
                                       j.get("additionalPlain", "")) if x and x.strip())
        job = Job(id=f"lever:{board}:{j.get('id')}", source="lever", company=company,
                  title=(j.get("text") or "").strip(), url=j.get("hostedUrl") or "",
                  apply_url=f"{j['hostedUrl'].rstrip('/')}/apply" if j.get("hostedUrl") else "",
                  location=(cats.get("location") or "").strip(), description=desc.strip(),
                  posted_at=iso(parse_time(j.get("createdAt"))))
        out.append(finish(job, seen, work_model=_map(j.get("workplaceType", ""), _WORKPLACE),
                          employment=_map(cats.get("commitment", ""), _EMPLOYMENT_MAP)))
    return out


def parse_ashby(data, board: str, company: str, seen: datetime) -> list[Job]:
    out = []
    for j in (data or {}).get("jobs", []):
        if j.get("isListed") is False:
            continue
        wm = _map(j.get("workplaceType", ""), _WORKPLACE) or ("remote" if j.get("isRemote") else "")
        job = Job(id=f"ashby:{board}:{j.get('id')}", source="ashby", company=company,
                  title=(j.get("title") or "").strip(), url=j.get("jobUrl") or j.get("applyUrl") or "",
                  apply_url=j.get("applyUrl") or (f"{j['jobUrl'].rstrip('/')}/application" if j.get("jobUrl") else ""),
                  location=(j.get("location") or "").strip(),
                  description=j.get("descriptionPlain") or _text(j.get("descriptionHtml", "")),
                  posted_at=iso(parse_time(j.get("publishedAt"))))
        out.append(finish(job, seen, work_model=wm, employment=_map(j.get("employmentType", ""), _EMPLOYMENT_MAP)))
    return out


def parse_comeet(data, board: str, company: str, seen: datetime) -> list[Job]:
    out = []
    uid = board.partition(":")[0]
    for j in data or []:
        read = comeet_fields(j)
        remote = (j.get("location") or {}).get("is_remote")
        wm = _map(j.get("workplace_type", ""), _WORKPLACE) or ("remote" if remote else "")
        job = Job(id=f"comeet:{uid}:{j.get('uid')}", source="comeet", company=read["company"] or company,
                  title=read["title"],
                  url=j.get("url_active_page") or j.get("url_comeet_hosted_page") or "",
                  apply_url=j.get("url_comeet_hosted_page") or "",
                  location=read["location"], description=read["text"],
                  posted_at=iso(parse_time(j.get("time_updated"))))
        out.append(finish(job, seen, work_model=wm, employment=_map(j.get("employment_type", ""), _EMPLOYMENT_MAP),
                          seniority=_map(j.get("experience_level", ""), _LEVEL_MAP)))
    return out


PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby, "comeet": parse_comeet}


# ---------------------------------------------------------------- boards read page by page
# Their list pages hold each job's title, place and date but not its text, so a job's own page is read too.
NEW_PAGES_PER_FETCH = 25  # job pages read per company per fetch; the other new jobs wait for the next fetch


def read_list_pages(read_page: Callable[[int, int], list[dict]], max_pages: int) -> list[dict]:
    """The cards of a board's list pages, `read_page(start, page)` each (`start` = cards so far, `page` counted from
    0), until an empty page or `max_pages`. A failing first page is the company's error; a failing later one ends the
    list."""
    cards = []
    for page in range(max_pages):
        try:
            found = read_page(len(cards), page)
        except Exception:  # noqa: BLE001
            if not cards:
                raise
            break
        if not found:
            break
        cards += found
    return cards


def read_new_cards(read_page: Callable[[int], list[dict]], max_pages: int) -> list[dict]:
    """read_list_pages for sites that list a job more than once (some show their last page again past the end): each
    `id` is kept once, and a page with nothing new ends the list. `read_page(page)` counts from 0."""
    found: set[str] = set()

    def read(_, page: int) -> list[dict]:
        cards = {c["id"]: c for c in read_page(page) if c["id"] not in found}
        found.update(cards)
        return list(cards.values())

    return read_list_pages(read, max_pages)


def listed_jobs(source: str, key: str, cards: list[dict], company: str, known: set[str],
                read_job: Callable[[dict], dict], seen: datetime) -> list[Job]:
    """Jobs from list-page cards ({id, title, company, location, posted, url}). A job in `known` comes without its
    text (the pool keeps it); a new job's page is read with read_job(card) -> {text, and title or location where the
    page knows them better}, for at most NEW_PAGES_PER_FETCH of them. A job whose page is not read (over that number,
    unreadable, empty, or the site asked for a pause) waits for the next fetch. read_job may also give `posted`."""
    out, reads, paused = [], 0, False
    for card in {c["id"]: c for c in cards}.values():
        jid, page = f"{source}:{key}:{card['id']}", {}
        if jid not in known:
            if paused or reads >= NEW_PAGES_PER_FETCH:
                continue
            reads += 1
            try:
                page = read_job(card)
            except RateLimited:
                paused = True
                continue
            except Exception:  # noqa: BLE001 (network or shape errors: try again next time)
                continue
            if not page.get("text"):
                continue
        job = Job(id=jid, source=source, company=card["company"] or company, title=page.get("title") or card["title"],
                  url=card["url"], location=page.get("location") or card["location"], description=page.get("text", ""),
                  posted_at=iso(parse_time(page.get("posted") or card["posted"])))
        out.append(finish(job, seen))
    return out


def _sf_date(text: str) -> str:
    """ISO date of a list page's "Dec 6, 2026" (the en_US pages) or "6 Dec 2026"; '' when neither."""
    for form in ("%b %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(text.strip(), form).date().isoformat()
        except ValueError:
            pass
    return ""


def parse_successfactors_rows(markup: str, base: str) -> list[dict]:
    """The job rows of a SuccessFactors search page. The place is read from the columns headed City, Country or
    Location when the site has them (some sites show the head office in the job's own location field)."""
    soup = BeautifulSoup(markup or "", "html.parser")
    place_cols = [th["id"] for th in soup.select("th[id]") if node_text(th).lower() in ("city", "country", "location")]
    out = []
    for row in soup.select("tr.data-row"):
        link = row.select_one("a.jobTitle-link")
        m = re.search(r"/(\d+)/?$", link.get("href", "")) if link else None
        if not m:
            continue
        place = ", ".join(t for col in place_cols if (t := node_text(row.select_one(f'td[headers="{col}"]'))))
        out.append({"id": m.group(1), "title": node_text(link), "company": "",
                    "location": place or node_text(row.select_one(".jobLocation")),
                    "posted": _sf_date(node_text(row.select_one(".jobDate"))),
                    "url": urllib.parse.urljoin(base, link["href"])})
    return out


def parse_successfactors_job(markup: str) -> str:
    """The text of a SuccessFactors job page."""
    body = BeautifulSoup(markup or "", "html.parser").select_one(".jobdescription, [itemprop=description]")
    return html_to_text(str(body)) if body else ""


SUCCESSFACTORS_PAGES = 10  # list pages read per company (25 jobs each)


def fetch_successfactors(board: str, company: str, fetch: Fetch, seen: datetime, known: set[str]) -> list[Job]:
    """A careers site run on SAP SuccessFactors, searched in one country."""
    host = board.partition(":")[0].lower()
    cards = read_list_pages(lambda start, _: parse_successfactors_rows(
        fetch(board_url("successfactors", board, start)), f"https://{host}/"), SUCCESSFACTORS_PAGES)
    return listed_jobs("successfactors", host, cards, company, known,
                       lambda card: {"text": parse_successfactors_job(fetch(card["url"]))}, seen)


def parse_linkedin_cards(markup: str) -> list[dict]:
    """The job cards of a LinkedIn list page: {id, title, company, location, posted, url}."""
    out = []
    for card in BeautifulSoup(markup or "", "html.parser").select(".base-search-card"):
        m = re.search(r"jobPosting:(\d+)", card.get("data-entity-urn") or "")
        if not m:
            continue
        posted = card.select_one("time")
        out.append({"id": m.group(1), "title": node_text(card.select_one(".base-search-card__title")),
                    "company": node_text(card.select_one(".base-search-card__subtitle")),
                    "location": node_text(card.select_one(".job-search-card__location")),
                    "posted": posted.get("datetime", "") if posted else "",
                    "url": f"https://www.linkedin.com/jobs/view/{m.group(1)}"})
    return out


LINKEDIN_PAGES = 10  # list pages read per company (about 10 jobs each)


def fetch_linkedin(board: str, company: str, fetch: Fetch, seen: datetime, known: set[str]) -> list[Job]:
    """A company's LinkedIn jobs."""
    cards = read_list_pages(lambda start, _: parse_linkedin_cards(fetch(board_url("linkedin", board, start))),
                            LINKEDIN_PAGES)
    return listed_jobs("linkedin", board.partition(":")[0], cards, company, known,
                       lambda card: parse_linkedin(fetch(linkedin_posting_url(card["id"]))) or {}, seen)


# ---------------------------------------------------------------- SmartRecruiters (JSON list and job ads)
SMARTRECRUITERS_PAGES = 5  # list pages read per company (100 jobs each)


def parse_smartrecruiters_list(data, name: str) -> list[dict]:
    out = []
    for j in (data or {}).get("content", []):
        loc = j.get("location") or {}
        out.append({"id": str(j.get("id")), "title": (j.get("name") or "").strip(), "company": "",
                    "location": loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("country"))
                                                                     if x),
                    "posted": j.get("releasedDate") or "", "url": f"https://jobs.smartrecruiters.com/{name}/{j.get('id')}"})
    return out


def parse_smartrecruiters_ad(data) -> str:
    """The text of a SmartRecruiters job ad (the company blurb left out)."""
    sections = ((data or {}).get("jobAd") or {}).get("sections") or {}
    parts = [sections.get(k) or {} for k in ("jobDescription", "qualifications", "additionalInformation")]
    return "\n\n".join(f"{p.get('title', '')}\n{_text(p.get('text', ''))}".strip() for p in parts if p.get("text"))


def fetch_smartrecruiters(board: str, company: str, fetch: Fetch, seen: datetime, known: set[str]) -> list[Job]:
    """A company's SmartRecruiters jobs in one country."""
    name = board.partition(":")[0]
    cards = read_list_pages(lambda start, _: parse_smartrecruiters_list(
        fetch(board_url("smartrecruiters", board, start)), name), SMARTRECRUITERS_PAGES)
    ad = f"https://api.smartrecruiters.com/v1/companies/{name}/postings/"
    return listed_jobs("smartrecruiters", name, cards, company, known,
                       lambda card: {"text": parse_smartrecruiters_ad(fetch(ad + card["id"]))}, seen)


# ---------------------------------------------------------------- Workday (JSON list and job pages)
WORKDAY_PAGES = 25      # list pages read per company (NVIDIA has some 350 jobs in Israel)
WORKDAY_PAGE_SIZE = 20  # the most Workday gives a page
_WORKDAY_SITE = re.compile(r"([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)")


def workday_site(board: str) -> tuple[str, str, str, str]:
    """(API address, careers site address, host, country) of a Workday board: HOST/SITE or HOST/SITE:Country."""
    site, _, country = re.sub(r"^https?://", "", board.strip()).partition(":")
    m = _WORKDAY_SITE.fullmatch(site.strip().rstrip("/"))
    if not m:
        raise ValueError("Workday needs the careers site's address (company.wd5.myworkdayjobs.com/Site or "
                         "company.wd5.myworkdayjobs.com/Site:Country)")
    host = m.group(0).partition("/")[0].lower()
    return (f"https://{host}/wday/cxs/{m.group(1).lower()}/{m.group(2)}", f"https://{host}/{m.group(2)}", host,
            country.strip() or "Israel")


def _facet_values(facets: list) -> list[tuple[str, str, str]]:
    """(parameter, id, name) of every facet value, nested ones included."""
    out = []
    for facet in facets or []:
        for value in facet.get("values") or []:
            if "values" in value:
                out += _facet_values([value])
            elif value.get("id"):
                out.append((facet.get("facetParameter", ""), value["id"], (value.get("descriptor") or "").strip()))
    return out


def workday_facet(facets: list, country: str) -> dict | None:
    """{facet parameter: [ids]} picking the country: its own value when a facet lists countries, else every place
    naming it ("Israel, Haifa", "Office - Israel - Tel Aviv") in the facet naming it most. None when nothing does."""
    values = _facet_values(facets)
    for param, vid, name in values:
        if name.lower() == country.lower():
            return {param: [vid]}
    word = re.compile(rf"\b{re.escape(country)}\b", re.I)
    by_param: dict[str, list[str]] = {}
    for param, vid, name in values:
        if word.search(name):
            by_param.setdefault(param, []).append(vid)
    if not by_param:
        return None
    param = max(by_param, key=lambda p: len(by_param[p]))
    return {param: by_param[param]}


def parse_workday_list(data, site_url: str) -> list[dict]:
    """The cards of a Workday list page; a job's id is its requisition number (the end of its address)."""
    out = []
    for j in (data or {}).get("jobPostings") or []:
        path = j.get("externalPath") or ""
        if not path:
            continue
        out.append({"id": path.rpartition("_")[2] or path, "title": (j.get("title") or "").strip(), "company": "",
                    "location": (j.get("locationsText") or "").strip(), "posted": "", "url": site_url + path,
                    "path": path})
    return out


def parse_workday_job(data) -> dict:
    """A Workday job's text, title, place and date."""
    info = (data or {}).get("jobPostingInfo") or {}
    return {"text": _text(info.get("jobDescription") or ""), "title": (info.get("title") or "").strip(),
            "location": (info.get("location") or "").strip(), "posted": info.get("startDate") or ""}


def fetch_workday(board: str, company: str, fetch: Fetch, seen: datetime, known: set[str]) -> list[Job]:
    """A company's Workday jobs in one country. Its facets (asked once, unfiltered) give the country's id; Workday
    repeats its last page past the end, so reading stops at the total it reports."""
    api, site_url, host, country = workday_site(board)
    query = {"appliedFacets": {}, "limit": WORKDAY_PAGE_SIZE, "offset": 0, "searchText": ""}
    facet = workday_facet(_json(fetch(api + "/jobs", query)).get("facets"), country)
    if facet is None:
        return []
    total = None

    def read_page(start: int, _) -> list[dict]:
        nonlocal total
        if total is not None and start >= total:
            return []
        data = _json(fetch(api + "/jobs", {**query, "appliedFacets": facet, "offset": start}))
        if total is None:
            total = data.get("total") or 0
        return parse_workday_list(data, site_url)

    cards = read_list_pages(read_page, WORKDAY_PAGES)
    return listed_jobs("workday", host, cards, company, known,
                       lambda card: parse_workday_job(_json(fetch(api + card["path"]))), seen)


# ---------------------------------------------------------------- Jobvite (one list page, job pages)
def parse_jobvite_list(markup: str, name: str) -> list[dict]:
    """The jobs on a Jobvite careers page: {id, title, location, url}, location the last part of its place line."""
    out = []
    for link in BeautifulSoup(markup or "", "html.parser").select(f'a[href*="/{name}/job/"]'):
        m = re.search(rf"/{re.escape(name)}/job/(\w+)", link["href"])
        if not m:
            continue
        place = [t for span in link.select(".jv-job-list-location span") if (t := node_text(span))]
        out.append({"id": m.group(1), "title": node_text(link.select_one(".jv-job-list-name")) or node_text(link),
                    "company": "", "location": place[-1] if place else "", "posted": "",
                    "url": f"https://jobs.jobvite.com/{name}/job/{m.group(1)}"})
    return out


def fetch_jobvite(board: str, company: str, fetch: Fetch, seen: datetime, known: set[str]) -> list[Job]:
    """A company's Jobvite jobs in one country (the careers page lists every country together)."""
    name, _, country = board.partition(":")
    country = country.strip() or "Israel"
    cards = [c for c in parse_jobvite_list(fetch(board_url("jobvite", board)), name)
             if detect_country(c["location"]).lower() == country.lower()]
    return listed_jobs("jobvite", name, cards, company, known,
                       lambda card: {"text": parse_posting(fetch(card["url"]))[0]["text"]}, seen)


# ---------------------------------------------------------------- Radancy (list pages, JobPosting job pages)
RADANCY_PAGES = 10  # list pages read per company (15 jobs each on the sites seen)


def parse_radancy_list(markup: str, base: str) -> list[dict]:
    out = []
    for link in BeautifulSoup(markup or "", "html.parser").select("a[data-job-id]"):
        out.append({"id": link["data-job-id"], "title": node_text(link.select_one("h1, h2, h3")) or node_text(link),
                    "company": "", "location": node_text(link.select_one('[class*="location"]')), "posted": "",
                    "url": urllib.parse.urljoin(base, link.get("href", ""))})
    return out


def fetch_radancy(board: str, company: str, fetch: Fetch, seen: datetime, known: set[str]) -> list[Job]:
    """A careers site run on Radancy (TalentBrew): one place's list pages; each job page carries JobPosting data."""
    cards = read_list_pages(lambda _, page: parse_radancy_list(
        fetch(board_url("radancy", board, page=page)), board_url("radancy", board)), RADANCY_PAGES)
    host = urllib.parse.urlsplit(board_url("radancy", board)).hostname
    def read(card: dict) -> dict:  # the list's place reads better than the JobPosting's ("Petah Tikva, 02, IL")
        found = parse_jsonld(fetch(card["url"])) or {}
        return {k: found.get(k, "") for k in ("text", "title", "posted")}
    return listed_jobs("radancy", host, cards, company, known, read, seen)


# ---------------------------------------------------------------- a careers site's own page of job links
def _job_links(soup, page_url: str, prefix: str) -> dict:
    """{link: job address} for a page's links on its own host whose path lies under `prefix` (not the page itself,
    nor the prefix), the fragment dropped."""
    host, here = urllib.parse.urlsplit(page_url).hostname, urllib.parse.unquote(urllib.parse.urlsplit(page_url).path)
    found = {}
    for a in soup.find_all("a", href=True):
        parts = urllib.parse.urlsplit(urllib.parse.urljoin(page_url, a["href"]))
        path = urllib.parse.unquote(parts.path)
        if parts.hostname == host and path.startswith(prefix) and path.rstrip("/") not in (prefix.rstrip("/"),
                                                                                            here.rstrip("/")):
            found[a] = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))
    return found


def _card(link, job_links: dict):
    """The largest block around a job link that links to no other job and holds no <h1> it did not already hold
    (a list item, or a card in a sidebar of other jobs)."""
    card = link
    while card.parent is not None and card.parent.name not in ("body", "html", "main") \
            and {job_links.get(a) for a in card.parent.find_all("a", href=True)} - {None} <= {job_links[link]} \
            and not (card.parent.find("h1") and not card.find("h1")):
        card = card.parent
    return card


def _card_title(link, job_links: dict) -> str:
    """A job link's title: a heading in its card, else the card's first line of text, else the link's own text."""
    card = _card(link, job_links)
    heading = card.select_one("h1, h2, h3, h4, h5")
    first = next((s.strip() for s in card.stripped_strings), "")
    return node_text(heading) or first or node_text(link)


def parse_job_links(markup: str, page_url: str, prefix: str) -> list[dict]:
    """The jobs a careers page links to (see _job_links), each titled from its card."""
    job_links = _job_links(BeautifulSoup(markup or "", "html.parser"), page_url, prefix)
    cards = {}
    for a, url in job_links.items():
        key = urllib.parse.unquote(urllib.parse.urlsplit(url).path)[len(prefix):].strip("/")
        if key and key not in cards:
            cards[key] = {"id": key, "title": _card_title(a, job_links), "company": "", "location": "", "posted": "",
                          "url": url}
    return list(cards.values())


def place_in_text(text: str) -> str:
    """The first city a job's text names, else its first region ('' when none)."""
    return next(iter(find_cities(text) or find_regions(text)), "")


def read_job_page(markup: str, url: str, prefix: str) -> dict:
    """A job page of a careers site: its text, its title (JobPosting or Comeet data, else the first <h1>), its
    place (the same data, else the first city or region the text names) and date. Blocks linking to other jobs (a
    sidebar of other openings) are dropped first, so their text is not taken for this job's."""
    soup = BeautifulSoup(markup or "", "html.parser")
    others = _job_links(soup, url, prefix)
    for card in {id(c): c for c in (_card(a, others) for a in others)}.values():
        card.decompose()
    found, source = parse_posting(str(soup))
    stated = source != "page"
    place = (found["location"] if stated else "") or place_in_text(found["text"])
    return {"text": found["text"], "title": found["title"] if stated else node_text(soup.select_one("h1")),
            "location": place, "posted": found.get("posted", "")}


def _json(raw):
    return json.loads(raw) if isinstance(raw, str) else raw


def parse_elbit_feed(data, company: str, seen: datetime) -> list[Job]:
    """Elbit Systems' job feed (elbitsystemscareer.com/cron/jobs.json): every open job with its text."""
    out = []
    for j in data or []:
        if str(j.get("status", "1")) != "1":
            continue
        text = "\n\n".join(t for t in (_text(j.get(k) or "") for k in ("description", "requirements", "skills")) if t)
        area = (j.get("area") or "").strip()
        job = Job(id=f"careers_page:elbitsystemscareer.com:{j.get('jobId')}", source="careers_page", company=company,
                  title=(j.get("jobTitle") or "").strip(), url=f"https://elbitsystemscareer.com/job/?jid={j.get('jobId')}",
                  location=f"{area}, Israel" if area else "Israel", description=text,
                  posted_at=iso(parse_time(j.get("openDate"))))
        out.append(finish(job, seen))
    return out


def parse_ness_feed(data, company: str, seen: datetime) -> list[Job]:
    """Ness's job list (www.ness-tech.co.il/careers/api/Careers/GetAllItems): every open job with its text. The
    recruiter's name and email in it are not kept."""
    out = []
    for j in (data or {}).get("allOrderDetailsList") or []:
        try:
            posted = datetime.strptime(j.get("lastUpdated") or "", "%d/%m/%Y").date().isoformat()
        except ValueError:
            posted = ""
        job = Job(id=f"careers_page:www.ness-tech.co.il:{j.get('index')}", source="careers_page", company=company,
                  title=(j.get("title") or "").strip(), url=f"https://www.ness-tech.co.il/careers/job/{j.get('index')}",
                  location=(j.get("posLocation") or "").strip(), description=_text(j.get("posDescription") or ""),
                  posted_at=iso(parse_time(posted)))
        out.append(finish(job, seen))
    return out


def parse_entrypoint_feed(data, company: str, seen: datetime) -> list[Job]:
    """Entrypoint's job list (www.entrypoint.co.il/api/careers): every open job, by department, with its text. The
    site has no page per job, so each links to the careers page. The recruiter's email in it is not kept."""
    out = []
    for j in (job for dep in (data or {}).get("departments") or [] for job in dep.get("jobs") or []):
        place = ", ".join(p for p in ((j.get("Order_place") or "").strip(), (j.get("location") or "").strip()) if p)
        job = Job(id=f"careers_page:www.entrypoint.co.il:{j.get('id')}", source="careers_page", company=company,
                  title=(j.get("title") or "").strip(), url=f"https://www.entrypoint.co.il/en/careers#{j.get('id')}",
                  location=place, description=tidy_text(j.get("notes_text") or ""),  # plain text, not HTML
                  posted_at=iso(parse_time(j.get("postedDate"))))
        out.append(finish(job, seen, employment=detect_employment(j.get("type") or "")))
    return out


# Careers sites whose own job feed (every job with its text, in one request) is read instead of their pages.
SITE_FEEDS = {
    "elbitsystemscareer.com": ("https://elbitsystemscareer.com/cron/jobs.json", parse_elbit_feed),
    "www.ness-tech.co.il": ("https://www.ness-tech.co.il/careers/api/Careers/GetAllItems", parse_ness_feed),
    "www.entrypoint.co.il": ("https://www.entrypoint.co.il/api/careers", parse_entrypoint_feed),
}


# ---------------------------------------------------------------- GotFriends (an agency's job lists, in Hebrew)
GOTFRIENDS_PAGES = 20  # list pages read per list (10 jobs each)


def parse_gotfriends_list(markup: str, base: str) -> list[dict]:
    """The jobs on a GotFriends list page, each with its whole text: {id, title, location, text, url}. The id is the
    card's job number (some links carry a title instead); some cards name no place."""
    out = []
    for item in BeautifulSoup(markup or "", "html.parser").select(".careers_list .item"):
        num, link = re.search(r"\d+", node_text(item.select_one(".career_num"))), item.select_one("a.position[href]")
        if not num or not link:
            continue
        out.append({"id": num.group(), "title": node_text(item.select_one(".title")) or node_text(link),
                    "location": node_text(item.select_one(".info-data")),
                    "text": "\n\n".join(t for d in item.select(".desc") if (t := html_to_text(str(d)))),
                    "url": urllib.parse.urljoin(base, link["href"])})
    return out


def fetch_gotfriends(url: str, company: str, fetch: Fetch, seen: datetime) -> list[Job]:
    """A GotFriends job list (www.gotfriends.co.il/jobslobby/<field>/<role>/), page by page."""
    base = urllib.parse.urlunsplit(urllib.parse.urlsplit(url)._replace(query=""))
    out = []
    for card in read_new_cards(lambda page: parse_gotfriends_list(fetch(f"{base}?page={page + 1}"), base),
                               GOTFRIENDS_PAGES):
        job = Job(id=f"careers_page:www.gotfriends.co.il:{card['id']}", source="careers_page", company=company,
                  title=card["title"], url=card["url"], location=card["location"] or place_in_text(card["text"]),
                  description=card["text"])
        out.append(finish(job, seen))
    return out


# ---------------------------------------------------------------- AllJobs (a job site's search results)
ALLJOBS_PAGES = 3  # list pages read per search (30 jobs each)
_ALLJOBS_AGO = re.compile(r"(\d+) (דקות|שעות|ימים)")
_ALLJOBS_UNITS = {"דקות": "minutes", "שעות": "hours", "ימים": "days"}


def _alljobs_date(text: str, seen: datetime) -> str:
    """When a card was posted: "לפני 21 שעות", "4 ימים" or "23/11/2026" ('' for anything else)."""
    if m := re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text):
        return iso(parse_time(f"{m[3]}-{m[2]:0>2}-{m[1]:0>2}"))
    if m := _ALLJOBS_AGO.search(text):
        return iso(seen - timedelta(**{_ALLJOBS_UNITS[m[2]]: int(m[1])}))
    return ""


def parse_alljobs_list(markup: str, base: str) -> list[dict]:
    """The jobs on an AllJobs results page, each with its whole text: {id, title, company, places, type, date, text,
    url}. English cards have the Hebrew ones' classes with "-ltr" added; boxes without a title are ads. The company is
    '' when the card keeps it confidential."""
    out = []
    for box in BeautifulSoup(markup or "", "html.parser").select("[id^=job-box-container]"):
        def part(name: str):
            return box.select_one(f".job-content-top-{name}, .job-content-top-{name}-ltr")
        title, places = part("title"), part("location")
        link = title and title.select_one("a[href]:has(h2)")
        if not link:
            continue
        company = node_text(title.select_one(".T14"))
        out.append({"id": box["id"].removeprefix("job-box-container"), "title": node_text(link),
                    "company": "" if company == "חברה חסויה" else company,
                    "places": [node_text(a) for a in places.select("a")] if places else [],
                    "type": node_text(part("type")), "date": node_text(part("date")),
                    "text": html_to_text(str(part("desc") or "")), "url": urllib.parse.urljoin(base, link["href"])})
    return out


def fetch_alljobs(url: str, company: str, fetch: Fetch, seen: datetime) -> list[Job]:
    """The first pages of an AllJobs search (the address of its results)."""
    parts = urllib.parse.urlsplit(url)
    search = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "page"]

    def read_page(page: int) -> list[dict]:
        query = urllib.parse.urlencode([("page", page + 1), *search], quote_via=urllib.parse.quote)
        return parse_alljobs_list(fetch(urllib.parse.urlunsplit(parts._replace(query=query))), url)

    out = []
    for card in read_new_cards(read_page, ALLJOBS_PAGES):
        job = Job(id=f"careers_page:www.alljobs.co.il:{card['id']}", source="careers_page",
                  company=card["company"] or company, title=card["title"], url=card["url"],
                  location=", ".join([*card["places"], "Israel"]), description=card["text"],
                  posted_at=_alljobs_date(card["date"], seen))
        out.append(finish(job, seen, work_model=detect_work_model(card["type"]),
                          employment=detect_employment(card["type"])))
    return out


# ---------------------------------------------------------------- Amazon (its own job search, as JSON)
AMAZON_LIST = ("https://www.amazon.jobs/en/search.json?normalized_country_code%5B%5D=ISR&sort=recent&result_limit=100"
               "&offset={}")
AMAZON_PAGES = 10  # list pages read (100 jobs each)
_AMAZON_TEXT = (("", "description"), ("Basic qualifications\n", "basic_qualifications"),
                ("Preferred qualifications\n", "preferred_qualifications"))


def fetch_amazon(url: str, company: str, fetch: Fetch, seen: datetime) -> list[Job]:
    """Amazon's jobs in Israel: every open job with its text."""
    out = []
    for j in read_new_cards(lambda page: _json(fetch(AMAZON_LIST.format(page * 100))).get("jobs") or [], AMAZON_PAGES):
        try:
            posted = datetime.strptime(j.get("posted_date") or "", "%B %d, %Y").date().isoformat()
        except ValueError:
            posted = ""
        job = Job(id=f"careers_page:www.amazon.jobs:{j.get('id_icims')}", source="careers_page", company=company,
                  title=(j.get("title") or "").strip(), url=urllib.parse.urljoin(url, j.get("job_path") or ""),
                  apply_url=j.get("url_next_step") or "",
                  location=", ".join(p for p in (j.get("city"), "Israel") if p),
                  description="\n\n".join(head + text for head, key in _AMAZON_TEXT if (text := _text(j.get(key) or ""))),
                  posted_at=iso(parse_time(posted)))
        stated = _map(j.get("job_schedule_type") or "", _EMPLOYMENT_MAP)  # "full-time" for internships too
        out.append(finish(job, seen, employment=detect_employment(job.title) or stated))
    return out


# Careers sites read page by page with a reader of their own.
SITE_READERS = {"www.gotfriends.co.il": fetch_gotfriends, "www.alljobs.co.il": fetch_alljobs,
                "www.amazon.jobs": fetch_amazon}


def fetch_careers_page(board: str, company: str, fetch: Fetch, seen: datetime, known: set[str]) -> list[Job]:
    """A careers site: its own reader or job feed when SITE_READERS or SITE_FEEDS knows one, else the jobs its list
    page links to."""
    url, host, prefix = careers_page(board)
    if host in SITE_READERS:
        return SITE_READERS[host](url, company, fetch, seen)
    if host in SITE_FEEDS:
        feed_url, parse = SITE_FEEDS[host]
        return parse(_json(fetch(feed_url)), company, seen)
    cards = parse_job_links(fetch(url), url, prefix)
    return listed_jobs("careers_page", host, cards, company, known,
                       lambda card: read_job_page(fetch(card["url"]), card["url"], prefix), seen)


PAGED = {"smartrecruiters": fetch_smartrecruiters, "jobvite": fetch_jobvite, "successfactors": fetch_successfactors,
         "radancy": fetch_radancy, "workday": fetch_workday, "careers_page": fetch_careers_page,
         "linkedin": fetch_linkedin}


def fetch_company(entry: dict, fetch: Fetch = http_get, seen: datetime | None = None,
                  known: set[str] = frozenset()) -> list[Job]:
    """One company's open jobs; `known` holds the ids already in the pool (paged boards skip re-reading those)."""
    ats, board = entry["ats"], entry["board"].strip()
    company = (entry.get("company") or board.partition(":")[0]).strip()
    if ats in PAGED:
        return PAGED[ats](board, company, fetch, seen or now_utc(), known)
    return PARSERS[ats](fetch(board_url(ats, board)), board, company, seen or now_utc())


def is_enabled(company: dict) -> bool:
    return company.get("enabled") is not False  # missing or null means on


Progress = Callable[[int, int, list[str]], None]  # (companies done, companies in all, the ones being read)
FETCH_WORKERS = 8  # boards read at a time: quick for a long list, still easy on the boards


def fetch_all(companies: list[dict], fetch: Fetch = http_get, *, seen: datetime | None = None,
              known: set[str] = frozenset(), progress: Progress = lambda done, total, current: None,
              ) -> tuple[list[Job], dict[str, str]]:
    """Every listed company's open jobs, in list order. A failing company is reported in `errors`, not raised.
    `progress(done, total, current)` is told each time a company starts or finishes; `current` names the companies
    being read, in list order."""
    seen = seen or now_utc()
    entries = [c for c in companies if c.get("ats") and c.get("board") and is_enabled(c)]
    done, reading, lock = 0, {}, threading.Lock()

    def report() -> None:
        progress(done, len(entries), [reading[i] for i in sorted(reading)])

    def one(i: int, entry: dict) -> list[Job] | str:
        nonlocal done
        with lock:
            reading[i] = entry.get("company") or entry["board"]
            report()
        try:
            result = fetch_company(entry, fetch, seen, known)
        except Exception as e:  # noqa: BLE001 (network, JSON and shape errors all mean "skip this company")
            result = f"{type(e).__name__}: {(str(e).splitlines() or [''])[0]}"  # httpx adds a help line
        with lock:
            done += 1
            del reading[i]
            report()
        return result

    jobs, errors = [], {}
    with ThreadPoolExecutor(FETCH_WORKERS) as pool:
        for entry, result in zip(entries, pool.map(one, range(len(entries)), entries)):
            if isinstance(result, str):
                errors[entry.get("company") or entry["board"]] = result
            else:
                jobs += result
    return jobs, errors


def manual_job(title: str, company: str = "", url: str = "", location: str = "", description: str = "",
               seen: datetime | None = None) -> Job:
    """A posting found by hand (any site), so it joins the same feed."""
    seen = seen or now_utc()
    key = url.strip() or f"{title}|{company}|{location}"
    jid = "manual:" + hashlib.sha1(key.encode()).hexdigest()[:12]
    return finish(Job(id=jid, source="manual", company=company.strip(), title=title.strip(), url=url.strip(),
                      location=location.strip(), description=description.strip(), posted_at=iso(seen)), seen)


def _web_address(value) -> str:
    url = str(value or "").strip()
    return url if re.match(r"https?://\S+$", url, re.I) else ""


def clean_companies(companies: list) -> list[dict]:
    """The followed companies as stored: known hiring systems with a board name, trimmed, `enabled` a bool, and `url`
    the company's careers page (kept for reference; '' when not a web address)."""
    return [{"ats": c["ats"], "board": c["board"].strip(), "company": str(c.get("company") or "").strip(),
             "enabled": is_enabled(c), "url": _web_address(c.get("url"))}
            for c in companies or [] if isinstance(c, dict) and c.get("ats") in ATS
            and isinstance(c.get("board"), str) and c["board"].strip()]
