"""Where a job's application form is, and the resume file to upload there (offline)."""
from backend.apply import files
from backend.apply.locate import resolve_apply_url
from tools.generate import PdfUnavailable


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
        "https://job-boards.greenhouse.io/acme/jobs/123"
    assert resolve_apply_url(job("https://gee.io/jobs/x1"), feed, no_fetch) == \
        "https://jobs.ashbyhq.com/gee/x1/application"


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
        "https://job-boards.greenhouse.io/acme/jobs/123"


def test_comeet_iframe():
    page = '<iframe src="https://www.comeet.com/jobs/acme/A1.00B/backend-developer/C4.F21?iframe=true"></iframe>'
    assert resolve_apply_url(job("https://acme.com/careers/backend"), [], lambda url: page) == \
        "https://www.comeet.com/jobs/acme/A1.00B/backend-developer/C4.F21"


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
        raise PdfUnavailable("LibreOffice is not installed")
    monkeypatch.setattr(files, "to_pdf", no_office)
    assert files.resume_file(version, job(), "", tmp_path).suffix == ".docx"
