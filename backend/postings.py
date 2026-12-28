"""Read a job posting from a link, pasted text or a screenshot, and spot postings already in the tracker.

Each step is a small function: normalize_url, fetch_posting (LinkedIn page → embedded JobPosting data → Comeet's page
→ the page's own text), guess_fields (for pasted text), ocr_image, find_duplicates. Nothing here calls an LLM.
"""
from __future__ import annotations

import html as html_lib
import io
import ipaddress
import json
import re
import socket
from contextlib import contextmanager
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests

TIMEOUT = 10.0
MAX_BYTES = 3_000_000
MAX_REDIRECTS = 5
MIN_COMPLETE = 400  # characters of posting text below which we ask the user to paste the rest
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/140.0 Safari/537.36",
           "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en,he;q=0.9"}
TRACKING = re.compile(r"^(utm_.*|ref|refid|trk|trkinfo|trackingid|lipi|src|source|fbclid|gclid|origin)$", re.I)
LINKEDIN_ID = re.compile(r"/jobs/view/(?:[^/?#]*-)?(\d{6,})")


class PostingError(Exception):
    """The link or image cannot be read; the message is shown to the user. `status` is the site's HTTP answer."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- links
def normalize_url(url: str) -> tuple[str, str]:
    """(normalized form, host) of a job link: lower-case host without www, no tracking parameters or fragment.

    LinkedIn links of any shape (/jobs/view/<slug>-<id>, ?currentJobId=<id>) become linkedin.com/jobs/view/<id>.
    """
    url = url.strip()
    if re.match(r"^\w+:(?!\d)", url) and not url.lower().startswith(("http:", "https:")):
        raise PostingError("That does not look like a web link.")
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
    except ValueError:  # such as an unclosed [ in the host
        raise PostingError("That does not look like a web link.") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PostingError("That does not look like a web link.")
    host = parts.hostname.lower().removeprefix("www.")
    query = parse_qsl(parts.query, keep_blank_values=False)
    if host.endswith("linkedin.com"):
        job_id = (LINKEDIN_ID.search(parts.path) or [None, dict(query).get("currentJobId")])[1]
        if job_id:
            return f"linkedin.com/jobs/view/{job_id}", "linkedin.com"
    kept = sorted((k, v) for k, v in query if not TRACKING.match(k))
    path = parts.path.rstrip("/")
    return host + path + (f"?{urlencode(kept)}" if kept else ""), host


def _check_public(url: str) -> None:
    """Refuse links that point into this machine or the local network."""
    host = urlsplit(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise PostingError(f"Could not find the site {host}.") from None
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise PostingError("Only public web pages can be read.")


behind_cloudflare: set[str] = set()  # hosts that challenged a plain request (while the app runs)


def challenged(resp) -> bool:
    """True when Cloudflare's bot check answered instead of the site."""
    return resp.headers.get("cf-mitigated") == "challenge"


@contextmanager
def _get_page(client: httpx.Client, url: str):
    """(answer, its body in chunks) of one GET, redirects not followed. A site whose bot check stops the plain request
    (NVIDIA's Workday) is asked again as Chrome asks, through curl_cffi, and from then on at once."""
    host = urlsplit(url).hostname
    if host not in behind_cloudflare:
        with client.stream("GET", url) as resp:
            if not challenged(resp):
                yield resp, resp.iter_bytes()
                return
        behind_cloudflare.add(host)
    try:
        with curl_requests.Session() as chrome, chrome.stream(
                "GET", url, timeout=TIMEOUT, impersonate="chrome", allow_redirects=False,
                headers={"Accept-Language": HEADERS["Accept-Language"]}) as resp:
            yield resp, resp.iter_content()
    except curl_requests.RequestsError:
        raise PostingError("The page could not be loaded.") from None


def fetch_html(url: str, max_bytes: int = MAX_BYTES) -> str:
    """The page at `url` (following up to 5 redirects, each checked), at most `max_bytes` (3 MB)."""
    with httpx.Client(headers=HEADERS, timeout=TIMEOUT, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _check_public(url)
            with _get_page(client, url) as (resp, chunks):
                if resp.is_redirect:
                    url = urljoin(url, resp.headers["location"])
                    continue
                if resp.status_code in (401, 403, 429, 999):
                    raise PostingError("The site blocks automatic reading.", resp.status_code)
                if resp.status_code >= 400:
                    raise PostingError(f"The site answered {resp.status_code}.", resp.status_code)
                body = b""
                for chunk in chunks:
                    body += chunk
                    if len(body) > max_bytes:
                        break
                return body[:max_bytes].decode(resp.encoding or "utf-8", errors="replace")
    raise PostingError("The link redirects too many times.")


# ---------------------------------------------------------------- page parsers
BLOCKS = ("p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "main", "header",
          "footer", "tr", "table", "blockquote", "pre", "dd", "dt", "br")


def html_to_text(html: str) -> str:
    """Readable text: one line per block element, list items as "- ", no blank lines."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()
    for tag in soup.find_all(BLOCKS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    for li in soup.find_all("li"):
        li.insert(0, "- ")
    return tidy_text(soup.get_text())


def tidy_text(text: str) -> str:
    """Each line's spaces collapsed; blank lines (and the lone "-" of an empty list item) dropped."""
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line and line != "-")


def node_text(node) -> str:
    """A tag's text on one line ('' for no tag)."""
    return " ".join(node.get_text(" ").split()) if node else ""


def linkedin_posting_url(job_id: str) -> str:
    """LinkedIn's job page for logged-out visitors, which parse_linkedin reads."""
    return f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"


def parse_linkedin(html: str) -> dict | None:
    """LinkedIn's job page for logged-out visitors (the jobs-guest endpoint)."""
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one(".show-more-less-html__markup, .description__text")
    if body is None:
        return None
    return {"title": node_text(soup.select_one(".top-card-layout__title, .topcard__title")),
            "company": node_text(soup.select_one(".topcard__org-name-link, .topcard__flavor")),
            "location": node_text(soup.select_one(".topcard__flavor--bullet")),
            "text": html_to_text(str(body))}


def _job_postings(node):
    if isinstance(node, list):
        for x in node:
            yield from _job_postings(x)
    elif isinstance(node, dict):
        kind = node.get("@type")
        if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
            yield node
        yield from _job_postings(node.get("@graph", []))


def _location(loc) -> str:
    loc = loc[0] if isinstance(loc, list) and loc else loc
    addr = loc.get("address", {}) if isinstance(loc, dict) else {}
    if isinstance(addr, list):  # AllJobs lists every city of a job
        addr = addr[0] if addr else {}
    if isinstance(addr, str):
        return addr
    parts = [addr.get(k) for k in ("addressLocality", "addressRegion", "addressCountry")]
    parts = [p.get("name", "") if isinstance(p, dict) else p for p in parts]
    return ", ".join(dict.fromkeys(p for p in parts if p))


def parse_jsonld(html: str) -> dict | None:
    """The schema.org JobPosting many job sites embed in the page."""
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for jp in _job_postings(data):
            org = jp.get("hiringOrganization")
            return {"title": html_lib.unescape(str(jp.get("title") or "")).strip(),
                    "company": str(org.get("name", "") if isinstance(org, dict) else org or ""),
                    "location": _location(jp.get("jobLocation")),
                    "text": html_to_text(str(jp.get("description") or "")), "posted": str(jp.get("datePosted") or "")}
    return None


def comeet_fields(job: dict) -> dict:
    """{title, company, location, text} of a job as Comeet describes it, in its API and in its own job pages."""
    loc = job.get("location") or {}
    place = (loc.get("name") or "").strip()
    if not place or re.match(r"(?:https?://|www\.)", place, re.I):  # some companies name the location by their website
        place = ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
    details = job.get("details") or (job.get("custom_fields") or {}).get("details") or []
    return {"title": (job.get("name") or "").strip(), "company": job.get("company_name") or "", "location": place,
            "text": "\n\n".join(f"{d.get('name') or ''}\n{html_to_text(d['value'])}".strip()
                                for d in details if d.get("value"))}


_COMEET_JOB = re.compile(r"\bPOSITION_DATA\s*=\s*")


def parse_comeet_page(html: str) -> dict | None:
    """A job page hosted by Comeet: its text is a template, and the job is in a variable of its script (null once the
    job is closed)."""
    start = _COMEET_JOB.search(html)
    if start is None:
        return None
    try:
        job, _ = json.JSONDecoder().raw_decode(html, start.end())
    except ValueError:
        return None
    return comeet_fields(job) if isinstance(job, dict) else None


def parse_page(html: str) -> dict:
    """Any page: the title and site name from meta tags, the text of <main>/<article> or the body."""
    soup = BeautifulSoup(html, "html.parser")

    def meta(prop):
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        return (tag.get("content") or "").strip() if tag else ""

    title = meta("og:title") or node_text(soup.title)
    for tag in soup(["nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup.body or soup
    return {"title": title, "company": meta("og:site_name"), "location": "", "text": html_to_text(str(body))}


_UNFILLED = re.compile(r"\{\{[^{}]+\}\}")  # {{position.name}}: a page its script never filled in


def parse_posting(html: str, *, linkedin: bool = False) -> tuple[dict, str]:
    """({title, company, location, text}, source) of a posting page: LinkedIn's guest page, the page's JobPosting
    data, Comeet's page, or else its own text with the fields guessed from it (source 'page'; all empty when the page
    is an unfilled template)."""
    for name, parser in (("linkedin", parse_linkedin if linkedin else None), ("jobposting", parse_jsonld),
                         ("comeet", parse_comeet_page)):
        if parser and (found := parser(html)) and found["text"]:
            return found, name
    found = parse_page(html)
    if _UNFILLED.search(found["text"]):
        return dict.fromkeys(("title", "company", "location", "text"), ""), "page"
    guessed = guess_fields(found["text"])
    return {k: found[k] or guessed[k] for k in ("title", "company", "location", "text")}, "page"


def fetch_posting(url: str) -> dict:
    """Read a posting from its link.

    Returns {url, normalized_url, host, title, company, location, text, sure: {field: bool}, complete, source, error}.
    A link that cannot be fetched is not an exception: `error` says why and `complete` is false, so the user pastes.
    """
    normalized, host = normalize_url(url)
    out = {"url": url.strip(), "normalized_url": normalized, "host": host, "title": "", "company": "",
           "location": "", "text": "", "sure": {"title": False, "company": False, "location": False},
           "complete": False, "source": "none", "error": None}
    linkedin = normalized.startswith("linkedin.com/jobs/view/")
    target = (linkedin_posting_url(normalized.rsplit('/', 1)[1]) if linkedin
              else out["url"] if "://" in out["url"] else "https://" + out["url"])
    try:
        html = fetch_html(target)
    except (PostingError, httpx.HTTPError) as e:
        out["error"] = str(e) if isinstance(e, PostingError) else "The page could not be loaded."
        return out
    found, source = parse_posting(html, linkedin=linkedin)
    if source != "page":
        out["sure"] = {k: bool(found[k]) for k in ("title", "company", "location")}
    out.update({k: found[k] for k in ("title", "company", "location", "text")}, source=source,
               complete=source != "page" and len(found["text"]) >= MIN_COMPLETE)
    if not out["text"]:
        out["error"] = "The page has no posting the app can read; the job may be closed."
    return out


# ---------------------------------------------------------------- pasted text
_LABELS = {
    "title": re.compile(r"^(?:job\s*title|title|position|role|תפקיד|שם\s*המשרה|משרה)\s*[:：\-–]\s*(.+)$", re.I),
    "company": re.compile(r"^(?:company|employer|hiring\s*company|חברה|שם\s*החברה|מעסיק|החברה)\s*[:：\-–]\s*(.+)$",
                          re.I),
    "location": re.compile(r"^(?:location|job\s*location|city|מיקום|אזור|עיר|מיקום\s*המשרה)\s*[:：\-–]\s*(.+)$", re.I),
}
_HIRING = re.compile(r"^(.{2,40}?)\s+(?:is\s+hiring|is\s+looking|מגייס(?:ת)?|מחפש(?:ת)?)\b", re.I)
_AT_COMPANY = re.compile(r"\bat\s+([A-Z][\w&.'\-]*(?:\s+[A-Z][\w&.'\-]*){0,3})")
CITIES = ("Tel Aviv", "Tel-Aviv", "Jerusalem", "Haifa", "Herzliya", "Ra'anana", "Raanana", "Petah Tikva",
          "Petach Tikva", "Rishon LeZion", "Rehovot", "Ramat Gan", "Netanya", "Kfar Saba", "Hod Hasharon",
          "Beer Sheva", "Be'er Sheva", "Yokneam", "Caesarea", "Airport City", "Holon", "Bnei Brak", "Givatayim",
          "Modiin", "Ashdod", "Ness Ziona", "Rosh HaAyin", "Kiryat Gat", "Remote",
          "תל אביב", "ירושלים", "חיפה", "הרצליה", "רעננה", "פתח תקווה", "פתח תקוה", "ראשון לציון", "רחובות",
          "רמת גן", "נתניה", "כפר סבא", "הוד השרון", "באר שבע", "יקנעם", "קיסריה", "איירפורט סיטי", "חולון",
          "בני ברק", "גבעתיים", "מודיעין", "אשדוד", "נס ציונה", "ראש העין", "קריית גת", "מהבית")
_CITY = re.compile("|".join(re.escape(c) for c in CITIES), re.I)


def guess_fields(text: str) -> dict:
    """Title, company and location from pasted posting text, by labels and simple patterns. All marked unsure."""
    lines = [ln.strip(" \t-•*|") for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and not ln.lower().startswith(("http://", "https://"))]
    found = {"title": "", "company": "", "location": ""}
    for ln in lines:
        for field, rx in _LABELS.items():
            m = rx.match(ln)
            if m and not found[field]:
                found[field] = m.group(1).strip()
    head = lines[:8]
    if not found["title"]:
        found["title"] = next((ln for ln in head if len(ln) <= 80 and not any(rx.match(ln) for rx in _LABELS.values())
                               and not _HIRING.match(ln)), "")
    if not found["company"]:
        for ln in head:
            m = _HIRING.match(ln) or _AT_COMPANY.search(ln)
            if m:
                found["company"] = m.group(1).strip()
                break
    if not found["location"]:
        m = _CITY.search("\n".join(lines[:40]))
        found["location"] = m.group(0) if m else ""
    return {**found, "text": text.strip(), "sure": {k: False for k in found}}


# ---------------------------------------------------------------- screenshots
def ocr_languages() -> list[str]:
    """The OCR languages to use: Hebrew and English when both are installed."""
    try:
        import pytesseract
        have = set(pytesseract.get_languages(config=""))
    except Exception:  # tesseract is not installed
        return []
    return [lang for lang in ("heb", "eng") if lang in have]


def ocr_image(data: bytes) -> dict:
    """{text, langs} read from a screenshot."""
    import pytesseract
    from PIL import Image, UnidentifiedImageError
    langs = ocr_languages()
    if not langs:
        raise PostingError("Tesseract OCR is not installed.")
    try:
        image = Image.open(io.BytesIO(data))
    except UnidentifiedImageError:
        raise PostingError("That file is not an image.") from None
    text = pytesseract.image_to_string(image, lang="+".join(langs))
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    return {"text": "\n".join(ln for ln in lines if ln), "langs": langs}


# ---------------------------------------------------------------- duplicates
_WORDS = re.compile(r"[\w#+]+")


def _shingles(text: str, n: int = 5) -> set[tuple[str, ...]]:
    words = _WORDS.findall(text.casefold())
    return {tuple(words[i:i + n]) for i in range(max(1, len(words) - n + 1))} if words else set()


def similarity(a: str, b: str) -> float:
    """How alike two posting texts are (Jaccard over 5-word shingles), 0..1."""
    sa, sb = _shingles(a), _shingles(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def find_duplicates(text: str, postings: list[dict], *, threshold: float = 0.8) -> list[dict]:
    """Jobs whose posting text is at least `threshold` alike, most alike first."""
    out = []
    for p in postings:
        s = similarity(text, p.get("posting", ""))
        if s >= threshold:
            out.append({k: p.get(k) for k in ("id", "title", "company", "created_at")} | {"similarity": round(s, 2)})
    return sorted(out, key=lambda d: -d["similarity"])
