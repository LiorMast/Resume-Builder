"""Fetch open jobs from the public job-board APIs that applicant-tracking systems publish for careers pages
(Greenhouse, Lever, Ashby, Comeet): no login and no HTML scraping. Postings found elsewhere are added by hand."""
from __future__ import annotations

import hashlib
import html
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Callable

import httpx

from backend.feed.pool import Job, finish, iso, now_utc, parse_time
from backend.postings import html_to_text

ATS = ("greenhouse", "lever", "ashby", "comeet")
ATS_HELP = {
    "greenhouse": "board token from boards.greenhouse.io/<token>",
    "lever": "company name from jobs.lever.co/<company>",
    "ashby": "organization from jobs.ashbyhq.com/<org>",
    "comeet": "COMPANY_UID:TOKEN from the company's Comeet careers API",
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


def http_get_json(url: str, timeout: float = 20) -> object:
    """GET a board API (always one of the fixed https hosts in board_url) as JSON."""
    resp = httpx.get(url, timeout=timeout, follow_redirects=True,
                     headers={"User-Agent": "resume-builder-job-fetcher/1.0", "Accept": "application/json"})
    resp.raise_for_status()
    return resp.json()


def _text(markup: str) -> str:
    """Plain text from board HTML. Greenhouse sends its HTML escaped, so it is unescaped first."""
    if not markup:
        return ""
    if "&lt;" in markup and "<" not in markup:
        markup = html.unescape(markup)
    return html_to_text(markup)


def board_url(ats: str, board: str) -> str:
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
    raise ValueError(f"unknown source {ats!r}; expected one of {', '.join(ATS)}")


def parse_greenhouse(data, board: str, company: str, seen: datetime) -> list[Job]:
    out = []
    for j in (data or {}).get("jobs", []):
        job = Job(id=f"greenhouse:{board}:{j.get('id')}", source="greenhouse",
                  company=j.get("company_name") or company, title=(j.get("title") or "").strip(),
                  url=j.get("absolute_url") or "", location=((j.get("location") or {}).get("name") or "").strip(),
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
                  location=(j.get("location") or "").strip(),
                  description=j.get("descriptionPlain") or _text(j.get("descriptionHtml", "")),
                  posted_at=iso(parse_time(j.get("publishedAt"))))
        out.append(finish(job, seen, work_model=wm, employment=_map(j.get("employmentType", ""), _EMPLOYMENT_MAP)))
    return out


def parse_comeet(data, board: str, company: str, seen: datetime) -> list[Job]:
    out = []
    uid = board.partition(":")[0]
    for j in data or []:
        loc = j.get("location") or {}
        place = loc.get("name") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
        desc = "\n\n".join(f"{d.get('name', '')}\n{_text(d.get('value', ''))}".strip()
                           for d in j.get("details") or [] if d.get("value"))
        wm = _map(j.get("workplace_type", ""), _WORKPLACE) or ("remote" if loc.get("is_remote") else "")
        job = Job(id=f"comeet:{uid}:{j.get('uid')}", source="comeet", company=j.get("company_name") or company,
                  title=(j.get("name") or "").strip(),
                  url=j.get("url_active_page") or j.get("url_comeet_hosted_page") or "",
                  location=(place or "").strip(), description=desc,
                  posted_at=iso(parse_time(j.get("time_updated"))))
        out.append(finish(job, seen, work_model=wm, employment=_map(j.get("employment_type", ""), _EMPLOYMENT_MAP),
                          seniority=_map(j.get("experience_level", ""), _LEVEL_MAP)))
    return out


PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby, "comeet": parse_comeet}


def fetch_company(entry: dict, fetch: Fetch = http_get_json, seen: datetime | None = None) -> list[Job]:
    ats, board = entry["ats"], entry["board"].strip()
    company = (entry.get("company") or board.partition(":")[0]).strip()
    return PARSERS[ats](fetch(board_url(ats, board)), board, company, seen or now_utc())


def is_enabled(company: dict) -> bool:
    return company.get("enabled") is not False  # missing or null means on


FETCH_WORKERS = 8  # boards read at a time: quick for a long list, still easy on the boards


def fetch_all(companies: list[dict], fetch: Fetch = http_get_json, *, seen: datetime | None = None
              ) -> tuple[list[Job], dict[str, str]]:
    """Every listed company's open jobs, in list order. A failing company is reported in `errors`, not raised."""
    seen = seen or now_utc()
    entries = [c for c in companies if c.get("ats") and c.get("board") and is_enabled(c)]

    def one(entry: dict) -> list[Job] | str:
        try:
            return fetch_company(entry, fetch, seen)
        except Exception as e:  # noqa: BLE001 (network, JSON and shape errors all mean "skip this company")
            return f"{type(e).__name__}: {(str(e).splitlines() or [''])[0]}"  # httpx adds a help line

    jobs, errors = [], {}
    with ThreadPoolExecutor(FETCH_WORKERS) as pool:
        for entry, result in zip(entries, pool.map(one, entries)):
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


def clean_companies(companies: list) -> list[dict]:
    """The followed companies as stored: known hiring systems with a board name, trimmed, `enabled` a bool."""
    return [{"ats": c["ats"], "board": c["board"].strip(), "company": str(c.get("company") or "").strip(),
             "enabled": is_enabled(c)}
            for c in companies or [] if isinstance(c, dict) and c.get("ats") in ATS
            and isinstance(c.get("board"), str) and c["board"].strip()]
