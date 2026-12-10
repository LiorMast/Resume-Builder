"""The browser layer on real Chromium: the form reader, the fillers and challenge detection (skipped without Chromium)."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from backend.apply import browser  # noqa: E402

pytestmark = pytest.mark.browser
FORM = Path(__file__).parent / "fixtures" / "apply" / "generic_form.html"
READ_BACK = """() => {
  const f = document.forms.apply, out = {};
  for (const n of ["first_name", "email", "phone", "linkedin", "notice_period", "salary", "start", "years", "why",
                   "he_first"]) out[n] = f.elements[n].value;
  out.authorized = f.elements.authorized.value;
  out.consent = f.elements.consent.checked;
  out.resume = f.elements.resume.files.length ? f.elements.resume.files[0].name : "";
  out.city = document.getElementById("city").dataset.value || "";
  return out;
}"""


@pytest.fixture(scope="module")
def playwright():
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    yield pw
    pw.stop()


@pytest.fixture(scope="module")
def chromium(playwright):
    try:
        instance = playwright.chromium.launch(headless=True)
    except Exception as e:  # Chromium not downloaded on this machine
        pytest.skip(f"Chromium is not available: {e}")
    yield instance
    instance.close()


@pytest.fixture
def page(chromium):
    tab = chromium.new_page()
    yield tab
    tab.close()


@pytest.fixture
def form(page):
    page.goto(FORM.as_uri())
    return page


def test_reader_finds_labels_kinds_required_and_options(form):
    questions = browser.read_form(form.main_frame)
    assert [(q["label"], q["kind"], q["required"], q["options"]) for q in questions] == [
        ("First name", "text", True, []),
        ("Email", "text", True, []),
        ("Phone", "text", False, []),
        ("LinkedIn profile", "text", False, []),
        ("Notice period", "text", False, []),
        ("Expected salary", "number", False, []),
        ("Earliest start date", "date", False, []),
        ("Years of experience", "choice", True, ["0-2", "3-5", "6+"]),
        ("Are you authorized to work in Israel?", "choice", True, ["Yes", "No"]),
        ("Resume/CV", "file", True, []),
        ("Why do you want to work here?", "long_text", False, []),
        ("שם פרטי", "text", True, []),
        ("Location", "choice", False, ["Tel Aviv", "Haifa"]),
        ("I agree to the privacy policy", "checkbox", False, []),
    ]
    assert [q["id"] for q in questions] == ["first_name", "email", "phone", "linkedin", "notice_period", "salary",
                                            "start", "years", "authorized", "resume", "why", "he_first", "city",
                                            "consent"]
    by_id = {q["id"]: q for q in questions}
    assert by_id["resume"]["accept"] == ".pdf,.doc,.docx" and by_id["first_name"]["name"] == "first_name"
    assert form.locator(by_id["authorized"]["locator"]).count() == 2
    assert [q["label"] for q in browser.read_form(form.frames[1])] == ["Referrer name", "Referrer email"]
    assert [q["id"] for q in browser.read_form(form.main_frame)] == [q["id"] for q in questions]


def test_best_frame_prefers_the_frame_with_the_form(page):
    page.set_content('<label for=q>Search</label><input id=q>'
                     '<iframe srcdoc="<label for=a>First name</label><input id=a>'
                     '<label for=b>Email</label><input id=b type=email>"></iframe>')
    frame = browser.best_frame(page)
    assert frame != page.main_frame and [q["label"] for q in browser.read_form(frame)] == ["First name", "Email"]
    page.set_content("<label for=a>First name</label><input id=a>")
    assert browser.best_frame(page) == page.main_frame


def test_fill_every_kind(form, tmp_path, monkeypatch):
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    resume = tmp_path / "Dana_Levi_CV.pdf"
    resume.write_bytes(b"%PDF")
    form.fill("#first_name", "Old value")
    values = {"first_name": "Dana", "email": "dana@example.com", "phone": "050-1234567", "linkedin": "",
              "notice_period": "30 days", "salary": "30000", "start": "2027-01-01", "years": "3-5",
              "authorized": "yes", "resume": "{{resume}}", "why": "Because " * 40, "he_first": "דנה",
              "city": "Haifa", "consent": "Yes"}
    frame = form.main_frame
    for q in browser.read_form(frame):
        value = values[q["id"]]
        browser.fill_answer(frame, q, {"qid": q["id"], "value": value, "source": "bank" if value else "blank"},
                            {"{{resume}}": resume})
    assert form.evaluate(READ_BACK) == {
        "first_name": "Dana", "email": "dana@example.com", "phone": "050-1234567", "linkedin": "",
        "notice_period": "30 days", "salary": "30000", "start": "2027-01-01", "years": "3-5",
        "why": "Because " * 40, "he_first": "דנה", "authorized": "yes", "consent": True,
        "resume": "Dana_Levi_CV.pdf", "city": "Haifa"}


def test_missing_combobox_option_raises_fill_error(form):
    city = next(q for q in browser.read_form(form.main_frame) if q["id"] == "city")
    with pytest.raises(browser.FillError, match="No option “Eilat” for “Location”"):
        browser.fill_answer(form.main_frame, city, {"qid": "city", "value": "Eilat", "source": "bank"}, {})


def test_detect_challenge_code_and_login(page):
    page.route("**/*", lambda route: route.abort())
    recaptcha = 'src="https://www.google.com/recaptcha/api2/bframe?k=x" srcdoc="x"'
    hcaptcha = 'src="https://newassets.hcaptcha.com/captcha/v1/a/static/hcaptcha.html#frame=challenge" srcdoc="x"'
    cases = [
        ("<label for=c>Verification code</label><input id=c>", "code"),
        ('<input placeholder="הזינו קוד אימות">', "code"),
        ("<label>Password <input type=password></label>", "login"),
        ('<input type=password style="display:none"><p>Thanks for applying</p>', ""),
        ('<label for=p>Promo code</label><input id=p>', ""),
        ('<div class="cf-turnstile" style="width:300px;height:65px"></div>', "captcha"),
        (f'<iframe {recaptcha} style="width:400px;height:580px"></iframe>', "captcha"),
        (f'<div style="visibility:hidden"><iframe {recaptcha}></iframe></div>', ""),
        (f'<iframe {hcaptcha} style="width:400px;height:580px"></iframe>', "captcha"),
    ]
    for html, want in cases:
        page.set_content(html)
        assert browser.detect_challenge(page) == want, html


def test_page_text_and_form_errors(page):
    page.set_content('<p>Apply now</p><label for=e>Email</label><input id=e aria-invalid=true>'
                     '<div role=alert>Please fix the errors below</div><span class="error" hidden>Old</span>'
                     '<iframe srcdoc="<p>Inside the frame</p>"></iframe>')
    assert "Apply now" in browser.page_text(page) and "Inside the frame" in browser.page_text(page)
    assert browser.form_errors(page.main_frame) == ["Please fix the errors below", "Email"]


def test_profile_dir_is_private(tmp_path, monkeypatch):
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    folder = browser.profile_dir()
    assert folder == tmp_path / "browser" and folder.is_dir() and folder.stat().st_mode & 0o777 == 0o700


def test_second_browser_on_one_profile_is_busy(tmp_path, monkeypatch, chromium):
    """Each Browser lives in its own thread, as in the worker; headless Chromium alone doesn't lock a profile."""
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    other_app, mine = browser.Browser(), browser.Browser()
    with ThreadPoolExecutor(1) as other_thread, ThreadPoolExecutor(1) as my_thread:
        other_thread.submit(lambda: other_app.page(headed=False)).result(timeout=60)
        try:
            with pytest.raises(browser.BrowserBusy):
                my_thread.submit(lambda: mine.page(headed=False)).result(timeout=60)
        finally:
            other_thread.submit(other_app.close).result(timeout=60)
        try:
            assert my_thread.submit(lambda: mine.page(headed=False).url).result(timeout=60) == "about:blank"
        finally:
            my_thread.submit(mine.close).result(timeout=60)


def test_generic_apply_flow(page):
    from backend.apply.sites import GENERIC
    url = (FORM.parent / "generic_apply.html").as_uri()
    frame = GENERIC.open(page, url)
    assert [q["id"] for q in GENERIC.questions(frame, url)] == ["first_name", "last_name", "email", "phone",
                                                                "linkedin", "resume"]
    button = GENERIC.submit_button(frame)
    assert button.count() == 1 and button.inner_text() == "Submit application"
    GENERIC.submit(frame)
    assert GENERIC.outcome(page) == "confirmed"

    frame = GENERIC.open(page, url + "?variant=error")
    GENERIC.submit(frame)
    assert GENERIC.outcome(page) == "error"


def test_generic_enters_a_code(page):
    from backend.apply.sites import GENERIC
    page.set_content("<p>We sent a code to your email.</p><label for=c>Verification code</label><input id=c>"
                     "<button type=submit onclick=\"document.body.innerHTML = document.getElementById('c').value"
                     " === '123456' ? '<p>Thank you for applying</p>' : '<p role=alert>Wrong code</p>'\">Submit</button>")
    GENERIC.enter_code(page, "123456")
    assert GENERIC.outcome(page) == "confirmed"
