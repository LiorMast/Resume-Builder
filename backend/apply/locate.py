"""Where a job's application form is: the hiring system's own form page when one can be found, else the posting."""
from __future__ import annotations

import re
from typing import Callable
from urllib.parse import urlsplit

from backend.postings import PostingError, fetch_html, normalize_url

ATS_HOSTS = {"job-boards.greenhouse.io", "job-boards.eu.greenhouse.io", "boards.greenhouse.io",
             "boards.eu.greenhouse.io", "jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com", "www.comeet.com",
             "comeet.com", "jobs.smartrecruiters.com"}
# the hiring system's form for a feed posting id. Greenhouse's is its form alone: a company that shows its Greenhouse
# jobs on its own site has its Greenhouse job page send back there.
_FORM_FROM_ID = {"greenhouse": "https://job-boards.greenhouse.io/embed/job_app?for={board}&token={id}",
                 "lever": "https://jobs.lever.co/{board}/{id}/apply",
                 "ashby": "https://jobs.ashbyhq.com/{board}/{id}/application"}
_FORM_SUFFIX = {"jobs.lever.co": "/apply", "jobs.eu.lever.co": "/apply", "jobs.ashbyhq.com": "/application"}
_GREENHOUSE_EMBED = re.compile(r"greenhouse\.io/embed/job_(?:board|app)(?:/js)?\?for=([\w-]+)")
_GH_JID = re.compile(r"gh_jid=(\d+)")
_UID = r"[0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3}"
_COMEET = re.compile(rf"https?://(?:www\.)?comeet\.com/jobs/[^/\s\"'<>]+/{_UID}/[^/\s\"'<>?#]+/{_UID}")
_WORKDAY_HOST = re.compile(r"(^|\.)myworkday(jobs|site)\.com$")
_WORKDAY_JOB = re.compile(r"https?://[\w.-]+\.myworkday(?:jobs|site)\.com/[^\s\"'<>]*?/job/[^\s\"'<>]+")


def _key(url: str) -> str:
    try:
        return normalize_url(url)[0]
    except PostingError:
        return ""


def _from_feed(urls: list[str], feed: list[dict]) -> str:
    wanted = {_key(u) for u in urls} - {""}
    for row in feed:
        data = row["data"]
        seen = [data.get("url", ""), data.get("apply_url", "")] + [a.get("url", "") for a in data.get("also_at") or []]
        if not wanted & {_key(u) for u in seen if u}:
            continue
        source, board, pid = (row["id"].split(":", 2) + ["", ""])[:3]
        if data.get("apply_url") and (_on_ats(data["apply_url"]) or source not in _FORM_FROM_ID):
            return data["apply_url"]
        if source in _FORM_FROM_ID:
            return _FORM_FROM_ID[source].format(board=board, id=pid)
    return ""


def _on_ats(url: str) -> bool:
    """Whether the link is on a hiring system's own site."""
    host = (urlsplit(url).hostname or "").lower()
    return host in ATS_HOSTS or bool(_WORKDAY_HOST.search(host))


def _ats_link(urls: list[str]) -> str:
    """A link on a hiring system's own site; a posting page there gains the form's path (Lever /apply, Ashby /application)."""
    for url in urls:
        if not _on_ats(url):
            continue
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        path = parts.path.rstrip("/")
        if host in _FORM_SUFFIX and len(path.strip("/").split("/")) == 2:
            return parts._replace(path=path + _FORM_SUFFIX[host]).geturl()
        return url
    return ""


def _from_page(url: str, fetch: Callable[[str], str]) -> str:
    """A Greenhouse or Comeet form embedded in a company's own careers page, or its link to the job on Workday."""
    try:
        page = fetch(url)
    except Exception:  # an unreachable page just means no embed was found
        return ""
    embed, jid = _GREENHOUSE_EMBED.search(page), _GH_JID.search(url) or _GH_JID.search(page)
    if embed and jid:
        return _FORM_FROM_ID["greenhouse"].format(board=embed[1], id=jid[1])
    found = _COMEET.search(page) or _WORKDAY_JOB.search(page)
    return found[0] if found else ""


def resolve_apply_url(job: dict, feed: list[dict], fetch: Callable[[str], str] = fetch_html) -> str:
    """The address of the job's application form ("" when the job has no link at all)."""
    if job.get("apply_url"):
        return job["apply_url"]
    urls = [link["url"] for link in job.get("links") or [] if link.get("url")]
    if not urls:
        return ""
    return _from_feed(urls, feed) or _ats_link(urls) or _from_page(urls[0], fetch) or urls[0]
