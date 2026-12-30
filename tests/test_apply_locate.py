"""Where a job's application form is, and the resume file to upload there (offline)."""
from backend.apply import files
from backend.apply.locate import resolve_apply_url
from backend.pdf import PdfUnavailable


def job(*urls, apply_url=""):
    return {"apply_url": apply_url, "links": [{"url": u} for u in urls], "title": "Backend Dev", "company": "Acme"}


def feed_row(pid, url, apply_url="", also_at=()):
    return {"id": pid, "data": {"id": pid, "url": url, "apply_url": apply_url, "also_at": list(also_at)}}


def no_fetch(url):
    raise AssertionError(f"should not fetch {url}")


def test_apply_url_on_the_job_wins():
    assert resolve_apply_url(job("https://acme.com/jobs/1", apply_url="https://jobs.lever.co/acme/1/apply"), [],
                             no_fetch) == "https://jobs.lever.co/acme/1/apply"


def test_feed_lookup_by_also_at():
    feed = [feed_row("comeet:U1:Q1", "https://acme.com/careers/q1",
                     apply_url="https://www.comeet.com/jobs/acme/U1.001/dev/Q1.002"),
            feed_row("lever:acme:9", "https://jobs.lever.co/acme/9",
                     also_at=[{"source": "greenhouse", "url": "https://www.acme.com/careers?gh_jid=77&utm_source=x"}])]
    assert resolve_apply_url(job("https://ACME.com/careers/q1/"), feed, no_fetch) == \
        "https://www.comeet.com/jobs/acme/U1.001/dev/Q1.002"
    assert resolve_apply_url(job("https://www.acme.com/careers?gh_jid=77"), feed, no_fetch) == \
        "https://jobs.lever.co/acme/9/apply"


def test_url_built_from_greenhouse_posting_id():
    feed = [feed_row("greenhouse:acme:123", "https://acme.com/open/123"),
            feed_row("ashby:gee:x1", "https://gee.io/jobs/x1")]
    assert resolve_apply_url(job("https://acme.com/open/123"), feed, no_fetch) == \
        "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=123"
    assert resolve_apply_url(job("https://gee.io/jobs/x1"), feed, no_fetch) == \
        "https://jobs.ashbyhq.com/gee/x1/application"


def test_greenhouse_job_on_a_company_page_goes_to_greenhouse_form():
    """A company that shows its Greenhouse jobs on its own site: the feed's link is that page, and Greenhouse's
    job page sends back to it, so the form is Greenhouse's embedded one. A link on Greenhouse itself is kept."""
    feed = [feed_row("greenhouse:acme:123", "https://www.acme.com/jobs/?gh_jid=123",
                     apply_url="https://www.acme.com/jobs/?gh_jid=123"),
            feed_row("greenhouse:nice:5", "https://boards.eu.greenhouse.io/nice/jobs/5?gh_jid=5",
                     apply_url="https://boards.eu.greenhouse.io/nice/jobs/5?gh_jid=5")]
    assert resolve_apply_url(job("https://www.acme.com/jobs/?gh_jid=123"), feed, no_fetch) == \
        "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=123"
    assert resolve_apply_url(job("https://boards.eu.greenhouse.io/nice/jobs/5?gh_jid=5"), feed, no_fetch) == \
        "https://boards.eu.greenhouse.io/nice/jobs/5?gh_jid=5"


def test_ats_link_passthrough_adds_lever_apply():
    assert resolve_apply_url(job("https://jobs.lever.co/acme/abc"), [], no_fetch) == "https://jobs.lever.co/acme/abc/apply"
    assert resolve_apply_url(job("https://jobs.lever.co/acme/abc/apply"), [], no_fetch) == \
        "https://jobs.lever.co/acme/abc/apply"
    assert resolve_apply_url(job("https://jobs.ashbyhq.com/gee/x1"), [], no_fetch) == \
        "https://jobs.ashbyhq.com/gee/x1/application"
    assert resolve_apply_url(job("https://job-boards.eu.greenhouse.io/aidoc/jobs/4876551101"), [], no_fetch) == \
        "https://job-boards.eu.greenhouse.io/aidoc/jobs/4876551101"


def test_greenhouse_embed_with_gh_jid():
    page = '<div id="grnhse_app"></div><script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script>'
    assert resolve_apply_url(job("https://www.acme.com/careers?gh_jid=123"), [], lambda url: page) == \
        "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=123"


def test_comeet_iframe():
    page = '<iframe src="https://www.comeet.com/jobs/acme/A1.00B/backend-developer/C4.F21?iframe=true"></iframe>'
    assert resolve_apply_url(job("https://acme.com/careers/backend"), [], lambda url: page) == \
        "https://www.comeet.com/jobs/acme/A1.00B/backend-developer/C4.F21"


def test_a_page_linking_many_comeet_jobs_gives_its_own_or_none():
    """Cognyte's page of a closed job lists its other jobs: the first of those is not the job applied to."""
    page = ('<a href="https://www.comeet.com/jobs/acme/A1.00B/account-manager/EB.47E">1</a>'
            '<a href="https://www.comeet.com/jobs/acme/A1.00B/dev/AC.C6D">2</a>')
    for own in ("https://acme.com/careers/ac.c6d/dev/", "https://acme.com/careers/dev-ac-c6d"):
        assert resolve_apply_url(job(own), [], lambda url: page) == "https://www.comeet.com/jobs/acme/A1.00B/dev/AC.C6D"
    for other in ("https://acme.com/careers/03.969/manager/", "https://acme.com/careers/"):
        assert resolve_apply_url(job(other), [], lambda url: page) == other


def test_workday_job_link_on_a_careers_page():
    """A company's careers page (Palo Alto's, on Radancy) links its job to Workday, beside a general sign-up link."""
    page = ('<a href="https://paloaltonetworks.wd5.myworkdayjobs.com/en-US/panwexternalcareers/introduceYourself?c=1">'
            'Join</a><a href="https://paloaltonetworks.wd5.myworkdayjobs.com/panwexternalcareers/job/Office---Israel'
            '---Tel-Aviv/AI-Lead_JR-024866-1/apply">Apply</a>')
    assert resolve_apply_url(job("https://jobs.paloaltonetworks.com/en/job/tel-aviv/ai-lead/47263/1"), [],
                             lambda url: page) == \
        "https://paloaltonetworks.wd5.myworkdayjobs.com/panwexternalcareers/job/Office---Israel---Tel-Aviv/" \
        "AI-Lead_JR-024866-1/apply"


def test_workday_and_smartrecruiters_links_are_hiring_system_links():
    fetched = []
    for url in ("https://acme.wd1.myworkdayjobs.com/External/job/Tel-Aviv/Dev_R1",
                "https://wd3.myworkdaysite.com/recruiting/acme/External/job/Tel-Aviv/Dev_R1",
                "https://jobs.smartrecruiters.com/Acme/744000165016440"):
        assert resolve_apply_url(job(url), [], fetched.append) == url
    assert fetched == []


def test_fallback_and_empty():
    def broken(url):
        raise OSError("down")
    assert resolve_apply_url(job("https://acme.com/careers/backend"), [], lambda url: "<p>no form here</p>") == \
        "https://acme.com/careers/backend"
    assert resolve_apply_url(job("https://acme.com/careers/backend"), [], broken) == "https://acme.com/careers/backend"
    assert resolve_apply_url(job(), [], no_fetch) == ""


def test_resume_file_formats(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "to_pdf", lambda resume: b"%PDF")
    monkeypatch.setattr(files, "to_docx", lambda resume: b"PK")
    version = {"resume": {"name": "Dana Levi", "title": "Backend Developer"}}
    pdf = files.resume_file(version, job(), "", tmp_path)
    assert pdf.name == "Dana_Levi_CV_Backend_Dev_Acme.pdf" and pdf.read_bytes() == b"%PDF"
    assert files.resume_file(version, job(), ".pdf,.doc,.docx", tmp_path).suffix == ".pdf"
    word = files.resume_file(version, job(), ".doc, .docx", tmp_path)
    assert word.suffix == ".docx" and word.read_bytes() == b"PK"

    def no_office(resume):
        raise PdfUnavailable("Chrome is not installed")
    monkeypatch.setattr(files, "to_pdf", no_office)
    assert files.resume_file(version, job(), "", tmp_path).suffix == ".docx"
