"""Which job board a job link comes from, so the feed can offer to follow it: the hiring system and board name read
from the link (and, for Comeet and Greenhouse jobs on a company's own site, from its page). What cannot be read is
left for the user to fill in."""
from __future__ import annotations

import re
import urllib.parse
from typing import Callable

from backend.feed.detect import _norm_company
from backend.postings import PostingError, fetch_html, normalize_url

FetchPage = Callable[[str], str]

# Hosts whose links start with the board name: jobs.lever.co/<company>/<job>.
_HOSTED = {"boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse", "jobs.lever.co": "lever",
           "jobs.ashbyhq.com": "ashby", "jobs.smartrecruiters.com": "smartrecruiters",
           "careers.smartrecruiters.com": "smartrecruiters", "jobs.jobvite.com": "jobvite"}
_COMEET = re.compile(r"/jobs/([^/]+)/([0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3})(?:/|$)")
_COMEET_TOKEN = re.compile(r'"token"\s*:\s*"([0-9A-Fa-f]{16,})"')
_COMEET_NAME = re.compile(r'"company_name"\s*:\s*"([^"]+)"')
_GREENHOUSE_EMBED = re.compile(r"greenhouse\.io/(?:embed/job_(?:board|app)(?:/js)?\?for=)?([\w-]+)")
_SUCCESSFACTORS_JOB = re.compile(r"/job/[^/]+/\d+/?$")
_SITES = ("careers_page", "radancy", "successfactors", "workday")  # boards known by their site's host


def board_keys(ats: str, board: str) -> set[str]:
    """What identifies a board whatever its options: the site's host for careers sites, each company number for
    LinkedIn, else the board name before any ':'."""
    board = board.strip()
    if not board:
        return set()
    if ats in _SITES:
        host = re.split(r"[/: ]", re.sub(r"^https?://", "", board, flags=re.I))[0].lower()
        return {f"site:{host.removeprefix('www.')}"}
    name = board.partition(":")[0].strip().lower()
    if ats == "linkedin":
        return {f"linkedin:{cid.strip()}" for cid in name.split(",") if cid.strip()}
    return {f"{ats}:{name}"}


def _keys(entry: dict) -> set[str]:
    company = _norm_company(entry.get("company") or "")
    return board_keys(entry["ats"], entry.get("board") or "") | ({f"company:{company}"} if company else set())


def is_new(suggestion: dict, companies: list[dict], skipped=()) -> bool:
    """True when no followed company has the suggestion's board or name, and the user did not ask to skip it."""
    keys = _keys(suggestion)
    return not (keys & set(skipped)) and not any(keys & _keys(c) for c in companies)


def _page(fetch_page: FetchPage, url: str) -> str:
    try:
        return fetch_page(url) or ""
    except (PostingError, OSError, ValueError):
        return ""


def _detect(parts: urllib.parse.SplitResult, fetch_page: FetchPage) -> dict:
    """{ats, board, url, company?} of a link; board '' when it has to be asked for."""
    host = (parts.hostname or "").lower()
    segments = [s for s in parts.path.split("/") if s]
    query = urllib.parse.parse_qs(parts.query)
    if host in _HOSTED and segments and segments[0] != "embed":
        return {"ats": _HOSTED[host], "board": segments[0], "url": f"https://{host}/{segments[0]}"}
    if host.removeprefix("www.") in ("comeet.com", "comeet.co") and (m := _COMEET.search(parts.path)):
        slug, uid = m.groups()
        page = _page(fetch_page, urllib.parse.urlunsplit(parts))
        token, name = _COMEET_TOKEN.search(page), _COMEET_NAME.search(page)
        return {"ats": "comeet", "board": f"{uid.upper()}:{token.group(1)}" if token else "",
                "url": f"https://www.comeet.com/jobs/{slug}/{uid.upper()}", "company": name.group(1) if name else ""}
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        return {"ats": "linkedin", "board": ",".join(query.get("f_C", [])), "url": ""}
    if "gh_jid" in query:
        m = _GREENHOUSE_EMBED.search(_page(fetch_page, urllib.parse.urlunsplit(parts)))
        board = m.group(1) if m else ""
        return {"ats": "greenhouse", "board": board, "url": f"https://boards.greenhouse.io/{board}" if board else ""}
    if _SUCCESSFACTORS_JOB.search(parts.path):
        return {"ats": "successfactors", "board": host, "url": f"https://{host}/"}
    parent = "/".join(segments[:-1])
    guess = f"{host}/{parent}" if parent else host
    return {"ats": "careers_page", "board": guess, "url": f"https://{guess}"}


def suggest_board(url: str, company: str = "", fetch_page: FetchPage = fetch_html) -> dict | None:
    """The board to follow for a job link: {ats, board, company, url, key, check}. `company` is what the posting
    named; `check` lists the fields the user has to fill in or confirm; `key` is what "don't ask again" remembers.
    None for what is not a web link."""
    try:
        normalize_url(url)
    except PostingError:
        return None
    url = url.strip()
    parts = urllib.parse.urlsplit(url if "://" in url else "https://" + url)
    if not parts.hostname or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", parts.hostname):
        return None
    found = _detect(parts, fetch_page)
    out = {"ats": found["ats"], "board": found["board"], "company": (found.get("company") or company).strip(),
           "url": found["url"]}
    out["check"] = [f for f in ("company", "board") if not out[f]] + (["board"] if out["ats"] == "careers_page" else [])
    keys = sorted(board_keys(out["ats"], out["board"]))
    company_key = _norm_company(out["company"])
    out["key"] = keys[0] if keys else f"company:{company_key}" if company_key else \
        f"site:{parts.hostname.lower().removeprefix('www.')}"
    return out
