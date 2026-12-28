"""backend/postings.py: offline, against small HTML fixtures and generated images."""
import io
import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import postings
from backend.postings import (PostingError, find_duplicates, guess_fields, html_to_text, normalize_url,
                              parse_comeet_page, parse_jsonld, parse_linkedin, parse_page, similarity)

DESCRIPTION = ("<p>We are looking for a <b>Backend Engineer</b> to build our APIs.</p><ul><li>3+ years of Python</li>"
               "<li>SQL and Docker</li></ul><p>" + "Our platform serves millions of requests every day. " * 10 + "</p>")

LINKEDIN = f"""<html><body><section class="top-card-layout">
<h2 class="top-card-layout__title topcard__title">Backend Engineer</h2>
<span class="topcard__flavor"><a class="topcard__org-name-link topcard__flavor--black-link" href="#">  Acme Ltd </a></span>
<span class="topcard__flavor topcard__flavor--bullet"> Tel Aviv-Yafo, Tel Aviv District, Israel </span></section>
<div class="show-more-less-html__markup">{DESCRIPTION}</div></body></html>"""

JSONLD = """<html><head><script type="application/ld+json">%s</script></head><body><main>ignored</main></body></html>""" % \
    json.dumps({"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "name": "Not this"},
        {"@type": "JobPosting", "title": "מפתח/ת Backend", "description": DESCRIPTION,
         "hiringOrganization": {"@type": "Organization", "name": "קפסולה"},
         "jobLocation": [{"@type": "Place", "address": {"addressLocality": "Herzliya",
                                                         "addressCountry": {"name": "Israel"}}}]}]},
        ensure_ascii=False)

PLAIN = """<html><head><title>QA Engineer | Wix Careers</title><meta property="og:site_name" content="Wix"></head>
<body><nav>Home Jobs About</nav><main><h1>QA Engineer</h1><p>Location: Tel Aviv</p><p>Test our editor.</p></main>
<footer>© Wix</footer></body></html>"""

# A job page hosted by Comeet: a template its script fills in, with the job itself in a variable of that script.
COMEET = """<html><head><title>Job opportunity: Backend Engineer at Acme</title></head><body>
<div><p>Thanks for your interest in {{company.name}}.</p><h2>{{ position.name }}</h2><p>Apply for this job</p></div>
<script>var COMPANY_DATA = {"name": "Acme", "description": "<p>About; Acme</p>"};
COMPANY_POSITIONS_DATA = null;
POSITION_DATA = %s;
CANDIDATE_DATA = null;</script></body></html>"""
COMEET_JOB = {"name": "Backend Engineer ", "uid": "CD.671", "company_name": "Acme",
              "location": {"name": "Tel Aviv, Israel", "city": "Tel Aviv-Yafo", "country": "IL"},
              "custom_fields": {"details": [{"name": "Description", "value": DESCRIPTION},
                                            {"name": "Requirements", "value": "<ul><li>Linux; {bash}</li></ul>"},
                                            {"name": "Benefits", "value": None}]}}


@pytest.mark.parametrize("url, expected", [
    ("https://www.linkedin.com/jobs/view/backend-engineer-at-acme-4012345678/?trk=public&refId=x",
     ("linkedin.com/jobs/view/4012345678", "linkedin.com")),
    ("linkedin.com/jobs/collections/recommended/?currentJobId=4012345678&origin=JYMBII",
     ("linkedin.com/jobs/view/4012345678", "linkedin.com")),
    ("https://il.linkedin.com/jobs/view/4012345678", ("linkedin.com/jobs/view/4012345678", "linkedin.com")),
    ("https://WWW.AllJobs.co.il/Search/UploadSingle.aspx?JobID=123&utm_source=x#top",
     ("alljobs.co.il/Search/UploadSingle.aspx?JobID=123", "alljobs.co.il")),
    ("https://careers.acme.com/jobs/42/", ("careers.acme.com/jobs/42", "careers.acme.com")),
])
def test_normalize_url(url, expected):
    assert normalize_url(url) == expected


def test_normalize_rejects_non_web_links():
    with pytest.raises(PostingError):
        normalize_url("mailto:jobs@acme.com")


def test_html_to_text_keeps_lists_and_lines():
    text = html_to_text("<div><p>Intro<br>line two</p><script>x()</script><ul><li>One</li><li>Two</li></ul></div>")
    assert text == "Intro\nline two\n- One\n- Two"


def test_parse_linkedin():
    got = parse_linkedin(LINKEDIN)
    assert (got["title"], got["company"], got["location"]) == ("Backend Engineer", "Acme Ltd",
                                                               "Tel Aviv-Yafo, Tel Aviv District, Israel")
    assert "- 3+ years of Python" in got["text"]
    assert parse_linkedin(PLAIN) is None


def test_parse_jsonld_reads_graph_and_hebrew():
    got = parse_jsonld(JSONLD)
    assert (got["title"], got["company"], got["location"]) == ("מפתח/ת Backend", "קפסולה", "Herzliya, Israel")
    assert "SQL and Docker" in got["text"]
    assert parse_jsonld(PLAIN) is None


def test_parse_jsonld_unescapes_title():
    page = JSONLD.replace("מפתח/ת Backend", "Backend &#8211; Team 7")
    assert parse_jsonld(page)["title"] == "Backend – Team 7"


@pytest.mark.parametrize("address, location", [
    ([{"@type": "PostalAddress", "addressLocality": "קדימה צורן", "addressCountry": "IL"}, {"addressLocality": "Haifa"}],
     "קדימה צורן, IL"),
    ([], ""),
])
def test_parse_jsonld_takes_the_first_of_several_addresses(address, location):
    job = {"@type": "JobPosting", "title": "QA", "description": "Testing.",
           "jobLocation": {"@type": "Place", "address": address}}
    page = f'<script type="application/ld+json">{json.dumps(job)}</script>'
    assert parse_jsonld(page)["location"] == location


def test_parse_comeet_page_reads_the_job_from_its_script():
    got = parse_comeet_page(COMEET % json.dumps(COMEET_JOB))
    assert (got["title"], got["company"], got["location"]) == ("Backend Engineer", "Acme", "Tel Aviv, Israel")
    assert got["text"].startswith("Description\nWe are looking for a Backend Engineer")
    assert got["text"].endswith("Requirements\n- Linux; {bash}")  # a section without text is left out


@pytest.mark.parametrize("page", [COMEET % "null", COMEET % "{broken", COMEET % "[1]", PLAIN])
def test_parse_comeet_page_without_a_job(page):
    assert parse_comeet_page(page) is None


def test_parse_page_falls_back_to_meta_and_main():
    got = parse_page(PLAIN)
    assert got["title"] == "QA Engineer | Wix Careers" and got["company"] == "Wix"
    assert "Test our editor." in got["text"] and "Home Jobs" not in got["text"] and "©" not in got["text"]


def _serve(monkeypatch, html):
    seen = []
    monkeypatch.setattr(postings, "fetch_html", lambda url: seen.append(url) or html)
    return seen


def test_fetch_posting_linkedin_uses_the_guest_page(monkeypatch):
    seen = _serve(monkeypatch, LINKEDIN)
    got = postings.fetch_posting("https://www.linkedin.com/jobs/view/4012345678/")
    assert seen == ["https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4012345678"]
    assert got["source"] == "linkedin" and got["complete"] and got["sure"] == {"title": True, "company": True,
                                                                                "location": True}
    assert got["normalized_url"] == "linkedin.com/jobs/view/4012345678" and got["error"] is None


def test_fetch_posting_jsonld_then_page(monkeypatch):
    _serve(monkeypatch, JSONLD)
    got = postings.fetch_posting("https://drushim.co.il/job/1")
    assert got["source"] == "jobposting" and got["complete"] and got["company"] == "קפסולה"
    _serve(monkeypatch, PLAIN)
    got = postings.fetch_posting("https://careers.wix.com/qa")
    assert got["source"] == "page" and not got["complete"] and not any(got["sure"].values())
    assert got["location"] == "Tel Aviv"  # guessed from the page text


def test_fetch_posting_reads_comeet(monkeypatch):
    _serve(monkeypatch, COMEET % json.dumps(COMEET_JOB))
    got = postings.fetch_posting("https://www.comeet.com/jobs/acme/E6.001/backend-engineer/CD.671")
    assert got["source"] == "comeet" and got["complete"] and all(got["sure"].values()) and got["error"] is None
    assert "3+ years of Python" in got["text"] and "{{" not in got["text"]


def test_fetch_posting_never_returns_an_unfilled_template(monkeypatch):
    """A closed Comeet job, or any site whose page is only filled in by its script."""
    _serve(monkeypatch, COMEET % "null")
    got = postings.fetch_posting("https://www.comeet.com/jobs/acme/E6.001/backend-engineer/CD.671")
    assert got["text"] == got["title"] == got["company"] == "" and not got["complete"]
    assert "closed" in got["error"]


def test_fetch_posting_reports_errors_instead_of_raising(monkeypatch):
    def fail(url):
        raise PostingError("The site answered 999.")
    monkeypatch.setattr(postings, "fetch_html", fail)
    got = postings.fetch_posting("https://alljobs.co.il/job/1")
    assert got["error"] == "The site answered 999." and not got["complete"] and got["text"] == ""


class _Page:
    """An answer of httpx or curl_cffi, read in chunks."""
    encoding = "utf-8"

    def __init__(self, status=200, text="", headers=None):
        self.status_code, self._text, self.headers = status, text, headers or {}
        self.is_redirect = "location" in self.headers

    def iter_bytes(self):
        yield self._text.encode()

    iter_content = iter_bytes


CHALLENGE = _Page(429, "Just a moment...", {"cf-mitigated": "challenge"})


@pytest.fixture
def sites(monkeypatch):
    """Fake sites: {address: page} as a plain client and as Chrome get them, and the requests made of each."""
    plain, chrome, asked = {}, {}, []

    def client(name, pages):
        class Client:
            def __init__(self, **_):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            @contextmanager
            def stream(self, method, url, **kw):
                asked.append((name, url))
                if name == "chrome":
                    assert kw["impersonate"] == "chrome" and kw["allow_redirects"] is False
                if isinstance(pages[url], Exception):
                    raise pages[url]
                yield pages[url]
        return Client

    monkeypatch.setattr(postings.httpx, "Client", client("plain", plain))
    monkeypatch.setattr(postings.curl_requests, "Session", client("chrome", chrome))
    monkeypatch.setattr(postings, "behind_cloudflare", set())
    monkeypatch.setattr(postings.socket, "getaddrinfo", lambda host, _: [
        (0, 0, 0, "", ("127.0.0.1" if host == "localhost" else "93.184.216.34", 0))])
    return SimpleNamespace(plain=plain, chrome=chrome, asked=asked)


def test_a_challenged_page_is_read_again_as_chrome(sites):
    a, b = "https://acme.wd5.myworkdayjobs.com/a", "https://acme.wd5.myworkdayjobs.com/b"
    sites.plain[a] = CHALLENGE
    sites.chrome.update({a: _Page(text=JSONLD), b: _Page(text="second")})
    got = postings.fetch_posting(a)
    assert got["complete"] and got["error"] is None and got["source"] == "jobposting"
    assert postings.fetch_html(b) == "second"
    assert sites.asked == [("plain", a), ("chrome", a), ("chrome", b)]  # then Chrome's way at once on that site


def test_a_page_without_the_check_is_read_once(sites):
    sites.plain.update({"https://acme.com/ok": _Page(text="fine"), "https://acme.com/busy": _Page(429)})
    assert postings.fetch_html("https://acme.com/ok") == "fine"
    with pytest.raises(PostingError, match="blocks automatic reading") as e:  # its own limit, not Cloudflare's check
        postings.fetch_html("https://acme.com/busy")
    assert e.value.status == 429 and [name for name, _ in sites.asked] == ["plain", "plain"]


def test_a_page_that_challenges_chrome_too_is_reported(sites):
    url = "https://acme.com/job"
    sites.plain[url] = sites.chrome[url] = CHALLENGE
    assert postings.fetch_posting(url)["error"] == "The site blocks automatic reading."
    sites.chrome[url] = postings.curl_requests.RequestsError("timed out")
    assert postings.fetch_posting(url)["error"] == "The page could not be loaded."


def test_a_redirect_behind_the_check_is_checked_too(sites):
    url = "https://acme.com/job"
    sites.plain[url] = CHALLENGE
    sites.chrome[url] = _Page(302, headers={"location": "http://localhost/admin"})
    with pytest.raises(PostingError, match="public"):
        postings.fetch_html(url)
    assert sites.asked == [("plain", url), ("chrome", url)]


def test_fetch_html_refuses_local_addresses():
    for url in ("http://127.0.0.1:8000/", "http://localhost/", "http://10.0.0.5/", "http://[::1]/"):
        with pytest.raises(PostingError, match="public"):
            postings.fetch_html(url)


@pytest.mark.parametrize("text, title, company, location", [
    ("Backend Engineer\nAcme is hiring!\nTel Aviv, hybrid\nWe build APIs.", "Backend Engineer", "Acme", "Tel Aviv"),
    ("Job title: QA Lead\nCompany: Wix\nLocation: Herzliya\n...", "QA Lead", "Wix", "Herzliya"),
    ("שם המשרה: מפתח/ת פייתון\nחברה: קפסולה פתרונות\nמיקום: פתח תקווה", "מפתח/ת פייתון", "קפסולה פתרונות",
     "פתח תקווה"),
    ("https://example.com/job\nDevOps Engineer at Monday Labs\nRemote friendly", "DevOps Engineer at Monday Labs",
     "Monday Labs", "Remote"),
])
def test_guess_fields(text, title, company, location):
    got = guess_fields(text)
    assert (got["title"], got["company"], got["location"]) == (title, company, location)
    assert not any(got["sure"].values())


def test_find_duplicates():
    base = "We are looking for a backend engineer to build APIs in Python with SQL and Docker on AWS every day"
    jobs = [{"id": 1, "title": "Backend", "company": "Acme", "posting": base, "created_at": "x"},
            {"id": 2, "title": "QA", "company": "Wix", "posting": "Manual and automated testing with Selenium."}]
    got = find_duplicates(base + " in Tel Aviv", jobs)
    assert [d["id"] for d in got] == [1] and got[0]["similarity"] >= 0.8
    assert find_duplicates("", jobs) == [] and similarity("a b c", "") == 0.0


def _image(text: str, font: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1400, 160), "white")
    ImageDraw.Draw(img).text((30, 40), text, fill="black", font=ImageFont.truetype(font, 48))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


@pytest.mark.skipif(not postings.ocr_languages() or not Path(FONT).exists(), reason="needs tesseract and DejaVu")
def test_ocr_reads_english():
    got = postings.ocr_image(_image("Backend Engineer at Acme", FONT))
    assert "Backend Engineer" in got["text"] and "eng" in got["langs"]


@pytest.mark.skipif("heb" not in postings.ocr_languages() or not Path(FONT).exists(),
                    reason="needs the Hebrew language pack: sudo apt install tesseract-ocr-heb")
def test_ocr_reads_hebrew():
    got = postings.ocr_image(_image("מפתח תוכנה", FONT))  # PIL draws logical order; tesseract reads it back
    assert "מפתח" in got["text"] or "חתפמ" in got["text"]


def test_ocr_rejects_non_images():
    if not postings.ocr_languages():
        pytest.skip("needs tesseract")
    with pytest.raises(PostingError, match="not an image"):
        postings.ocr_image(b"not an image")
