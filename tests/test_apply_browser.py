"""The browser layer on real Chromium: the form reader, the fillers and challenge detection (skipped without Chromium)."""
import http.server
import json
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Error as PlaywrightError  # noqa: E402

from backend.apply import browser, driver, runner, sites, timing  # noqa: E402
from backend.apply.sites import Recipe  # noqa: E402
from humanbrowser import chrome  # noqa: E402
from humanbrowser.captchas import Result  # noqa: E402
from humanbrowser.errors import StartFailed  # noqa: E402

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
    assert (by_id["first_name"]["locator"], by_id["phone"]["locator"]) == ("#first_name", 'input[name="phone"]')
    form.evaluate("() => { for (const id of ['first_name', 'city']) { const e = document.getElementById(id); "
                  "e.outerHTML = e.outerHTML; } }")  # a page that re-creates its controls (React) drops our tags
    assert all(form.locator(by_id[k]["locator"]).count() == 1 for k in ("first_name", "city", "phone"))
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


def test_reader_reads_only_within_the_given_part(page):
    page.set_content('<label for=s>Search jobs</label><input id=s>'
                     '<div id=dialog><label for=e>Email</label><input id=e type=email></div>')
    assert [q["label"] for q in browser.read_form(page.main_frame, within="#dialog")] == ["Email"]
    assert browser.read_form(page.main_frame, within="#gone") == []


SHADOW_FORM = """<x-field id=first></x-field><x-field id=last></x-field>
<script>
  for (const [id, label] of [["first", "First name"], ["last", "Last name"]]) {
    document.getElementById(id).attachShadow({mode: "open"}).innerHTML =
      `<label for=${id}-input>${label}*</label><input id=${id}-input required>`;
  }
</script>"""


def test_reader_reads_controls_inside_open_shadow_roots_and_fills_them(page, monkeypatch):
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.set_content(SHADOW_FORM)
    frame = page.main_frame
    questions = browser.read_form(frame)
    assert [(q["label"], q["required"]) for q in questions] == [("First name", True), ("Last name", True)]
    browser.fill_answer(frame, questions[1], {"qid": questions[1]["id"], "value": "Levi", "source": "bank"}, {})
    assert page.locator("#last-input").input_value() == "Levi"


# web components as SmartRecruiters builds them: the control inside has the same id as its component, an error shows
# inside the component, and the options offered as you type get their text slotted in from their own component
SAME_ID_FORM = """<x-input id=first-name-input></x-input><x-city id=city></x-city>
<script>
  customElements.define("x-option", class extends HTMLElement {
    constructor() { super(); this.attachShadow({mode: "open"}).innerHTML = "<div role=option><slot></slot></div>"; }
  });
  document.getElementById("first-name-input").attachShadow({mode: "open"}).innerHTML =
    `<label for=first-name-input>First name*</label><input id=first-name-input required aria-invalid=true>
     <div role=alert>Please enter your first name</div>`;
  const city = document.getElementById("city").attachShadow({mode: "open"});
  city.innerHTML = `<label for=city>City</label><input id=city role=combobox aria-controls=menu><div id=menu></div>`;
  const menu = city.getElementById("menu");
  city.querySelector("input").addEventListener("input", (e) => {
    menu.innerHTML = e.target.value.length < 3 ? "" :
      "<x-option>Tel Aviv-Yafo, Israel</x-option><x-option>Tel Mond, Israel</x-option>";
  });
  menu.addEventListener("click", (e) => { city.querySelector("input").value = e.target.textContent; });
</script>"""


def test_reader_fills_a_web_component_whose_control_shares_its_id(page, monkeypatch):
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.set_content(SAME_ID_FORM)
    frame = page.main_frame
    first, city = browser.read_form(frame)
    browser.fill_answer(frame, first, {"qid": first["id"], "value": "Dana", "source": "bank"}, {})
    assert page.locator("x-input input").input_value() == "Dana"
    browser.fill_answer(frame, city, {"qid": city["id"], "value": "Tel Aviv", "source": "profile"}, {})
    assert page.locator("x-city input").input_value() == "Tel Aviv-Yafo, Israel"


def test_form_errors_inside_web_components_are_read(page):
    page.set_content(SAME_ID_FORM)
    assert browser.form_errors(page.main_frame) == ["Please enter your first name", "First name*"]


def test_reader_skips_honeypots(page):
    page.set_content('<form><label for=e>Email</label><input id=e type=email>'
                     '<label for=h>If you are human, leave this field blank.</label><input id=h></form>')
    assert [q["label"] for q in browser.read_form(page.main_frame)] == ["Email"]


def test_reader_finds_a_cv_input_hidden_behind_an_attach_button(page, tmp_path):
    page.set_content('<form><label for=e>Email</label><input id=e type=email>'
                     '<input type=button value="* צרף קובץ">'
                     '<div style="display:none"><input type=file name=cv-file accept=".pdf,.docx"></div></form>')
    questions = browser.read_form(page.main_frame)
    assert [(q["name"], q["kind"], q["accept"]) for q in questions] == [("", "text", ""),
                                                                        ("cv-file", "file", ".pdf,.docx")]
    resume = tmp_path / "cv.pdf"
    resume.write_bytes(b"%PDF")
    browser.fill_answer(page.main_frame, questions[1], {"qid": "cv-file", "value": "{{resume}}", "source": "file"},
                        {"{{resume}}": resume})
    assert page.evaluate("() => document.querySelector('[name=cv-file]').files[0].name") == "cv.pdf"


def _png_size(shot: bytes) -> tuple[int, int]:
    return int.from_bytes(shot[16:20], "big"), int.from_bytes(shot[20:24], "big")


def test_form_shot_shows_the_form_frame_even_below_the_fold(page):
    page.set_viewport_size({"width": 800, "height": 600})
    page.set_content('<div style="height:3000px">Posting</div>'
                     '<iframe style="width:300px;height:900px;border:0" srcdoc="<label for=a>First name</label>'
                     '<input id=a>"></iframe>')
    frame = browser.best_frame(page)
    assert _png_size(browser.form_shot(page, frame)) == (300, 900)
    assert _png_size(browser.form_shot(page, page.main_frame))[1] > 3000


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


BOXES = """<label><input type=checkbox id=news checked> Send me the newsletter</label>
<label><input type=checkbox id=terms checked style="display:none"><span>I agree to the terms</span></label>
<label for=note>Anything else?</label><input id=note>"""


def test_a_checkbox_is_set_to_its_answer(page, monkeypatch):
    """A box the site ticked ahead is unticked for a No (a marketing opt-in), and a styled box hidden behind its label
    that is ticked already stays ticked for a Yes. An answer left blank, then given in review, is filled."""
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.set_content(BOXES)
    by_id = {q["id"]: q for q in browser.read_form(page.main_frame)}
    for qid, value, source in (("news", "No", "blank"), ("terms", "Yes", "bank"), ("note", "Hi", "blank")):
        browser.fill_answer(page.main_frame, by_id[qid], {"qid": qid, "value": value, "source": source}, {})
    assert page.evaluate("[news.checked, terms.checked, note.value]") == [False, True, "Hi"]


SEARCH_BOX = """<label for=country>Country</label><input id=country role=combobox aria-controls=list>
<ul id=list role=listbox></ul>
<script>
  const box = document.getElementById("country"), list = document.getElementById("list");
  const all = ["Isle of Man +44", "Israel +972", "Italy +39"];
  box.addEventListener("input", () => {
    list.innerHTML = all.filter((c) => c.toLowerCase().startsWith(box.value.toLowerCase()))
      .map((c) => `<li role=option>${c}</li>`).join("");
  });
  list.addEventListener("click", (e) => { box.dataset.value = e.target.textContent; list.innerHTML = ""; });
</script>"""


def test_search_combobox_takes_the_option_that_starts_with_the_value(page, monkeypatch):
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.set_content(SEARCH_BOX)
    country = browser.read_form(page.main_frame)[0]
    assert (country["label"], country["kind"], country["options"]) == ("Country", "choice", [])
    browser.fill_answer(page.main_frame, country, {"qid": "country", "value": "Israel", "source": "bank"}, {})
    assert page.eval_on_selector("#country", "e => e.dataset.value") == "Israel +972"
    page.set_content(SEARCH_BOX)
    known = dict(browser.read_form(page.main_frame)[0], options=["Israel", "Italy"])  # known options: exact only
    with pytest.raises(browser.FillError):
        browser.fill_answer(page.main_frame, known, {"qid": "country", "value": "Israel", "source": "bank"}, {})


def test_phone_is_filled_whole_where_typing_plus_opens_a_country_list(page, monkeypatch):
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.set_content('<label for=tel>Phone</label><input type=tel id=tel><input aria-label=Search id=search>'
                     '<script>tel.addEventListener("keydown", e => { if (e.key === "+") { e.preventDefault(); '
                     'search.focus(); } }); tel.addEventListener("blur", () => { tel.value = tel.value.replace("+972-", ""); '
                     '});</script>')  # what a phone widget with its own country code does: "+" opens its list, and
    phone = browser.read_form(page.main_frame)[0]  # leaving the field shows the number without the country code
    browser.fill_answer(page.main_frame, phone, {"qid": "tel", "value": "+972-52-597-6330", "source": "profile"}, {})
    assert page.input_value("#tel") == "52-597-6330" and page.input_value("#search") == ""


def test_button_group_takes_the_matching_button(page, monkeypatch):
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.set_content('<div id=yn><button type=button onclick="this.dataset.on=1">Yes</button>'
                     '<button type=button onclick="this.dataset.on=1">No</button></div>')
    question = {"id": "onsite", "label": "Can you work onsite?", "kind": "yes_no", "required": True,
                "options": ["Yes", "No"], "locator": "#yn"}
    browser.fill_answer(page.main_frame, question, {"qid": "onsite", "value": "לא", "source": "bank"}, {})
    assert page.eval_on_selector_all("button", "bs => bs.map(b => b.dataset.on || '')") == ["", "1"]
    with pytest.raises(browser.FillError):
        browser.fill_answer(page.main_frame, question, {"qid": "onsite", "value": "Maybe", "source": "bank"}, {})

    page.set_content('<div id=langs><label><input type=checkbox name=he>Hebrew</label><label><input type=checkbox '
                     'name=en>English</label><label><input type=checkbox name=ar>Arabic</label></div>')
    question = {"id": "langs", "label": "Languages", "kind": "multi_choice", "required": True,
                "options": ["Hebrew", "English", "Arabic"], "locator": "#langs"}
    browser.fill_answer(page.main_frame, question, {"qid": "langs", "value": ["English", "Hebrew"], "source": "bank"},
                        {})
    assert page.eval_on_selector_all("input", "bs => bs.map(b => b.checked)") == [True, True, False]


def test_missing_combobox_option_raises_fill_error(form):
    city = next(q for q in browser.read_form(form.main_frame) if q["id"] == "city")
    with pytest.raises(browser.FillError, match="No option “Eilat” for “Location”"):
        browser.fill_answer(form.main_frame, city, {"qid": "city", "value": "Eilat", "source": "bank"}, {})


def test_detect_challenge_code_and_login(page):
    """Captcha boxes and puzzles are found by their frames: see test_apply_captcha."""
    page.route("**/*", lambda route: route.abort())
    cases = [
        ("<label for=c>Verification code</label><input id=c>", "code"),
        ('<input placeholder="הזינו קוד אימות">', "code"),
        ("<label>Password <input type=password></label>", "login"),
        # a sign-in (or make-an-account) page with a captcha: signing in is what is asked (SuccessFactors)
        ('<label>Password <input type=password></label><div class="cf-turnstile" style="width:300px;height:65px">'
         '</div>', "login"),
        ('<input type=password style="display:none"><p>Thanks for applying</p>', ""),
        ('<label for=p>Promo code</label><input id=p>', ""),
        ('<div class="cf-turnstile" style="width:300px;height:65px"></div>', "captcha"),
        ('<div class="cf-turnstile" style="width:300px;height:65px">'
         '<input type=hidden name=cf-turnstile-response value=token></div>', ""),  # answered
    ]
    for html, want in cases:
        page.set_content(html)
        assert browser.detect_challenge(page) == want, html


MODAL = """<div id=outlet></div><label for=search>Search</label><input id=search><script>
  document.getElementById("outlet").attachShadow({mode: "open"}).innerHTML = `<div role=dialog class=modal>
    <label for=years>Years of Python</label><input id=years>
    <fieldset><legend>Do you live in Israel?</legend><input type=radio name=live id=y><label for=y>Yes</label>
      <input type=radio name=live id=n><label for=n>No</label></fieldset></div>`;
</script>"""


def test_a_form_inside_a_shadow_root_can_be_read_without_leaving_a_mark(page):
    page.set_content(MODAL)
    marks = "document.getElementById('outlet').shadowRoot.innerHTML.includes('data-rb-')"
    read = browser.read_form(page.main_frame, within=".modal", mark=False)
    assert [(q["label"], q["options"]) for q in read] == [("Years of Python", []), ("Do you live in Israel?", ["Yes", "No"])]
    assert [page.locator(q["locator"]).count() for q in read] == [1, 2] and not page.evaluate(marks)
    browser.read_form(page.main_frame, within=".modal")
    assert page.evaluate(marks)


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


class Window:
    """A shown Chrome's tab on a desktop that takes its time (Wayland): asked to maximize, the window is maximized
    `after` ms later (never, when None) and its page is redrawn at the new size `drawn` ms after that."""
    def __init__(self, state="normal", after=0, drawn=0):
        self.context, self.clock, self.asked = self, 0, []
        self.state, self.after, self.drawn, self.at = state, after, drawn, None

    def new_cdp_session(self, page):
        return self

    def send(self, method, params=None):
        if method == "Browser.setWindowBounds":
            self.asked.append(params["bounds"]["windowState"])
            if self.state in ("minimized", "fullscreen") and self.asked[-1] != "normal":
                raise PlaywrightError("To maximize a minimized or fullscreen window, restore it to normal state first.")
            self.state = "normal"
            self.at = self.clock if self.asked[-1] == "maximized" and self.after is not None else None
        return {"windowId": 1, "bounds": {"windowState": "maximized" if self._since(self.after or 0) else self.state}}

    def _since(self, ms):
        return self.at is not None and self.clock >= self.at + ms

    def detach(self):
        pass

    def wait_for_timeout(self, ms):
        self.clock += ms

    def evaluate(self, script):
        return [1853, 927] if self._since((self.after or 0) + self.drawn) else [1365, 646]


def test_maximizing_waits_until_the_page_has_its_new_size():
    window = Window(after=900, drawn=300)
    assert browser.maximize(window)
    assert window.asked == ["maximized"] and window.evaluate("size") == [1853, 927]


@pytest.mark.parametrize("state", ["minimized", "fullscreen"])
def test_a_minimized_or_fullscreen_window_is_restored_before_maximizing(state):
    window = Window(state)
    assert browser.maximize(window) and window.asked == ["normal", "maximized"]


def test_a_window_that_never_maximizes_is_used_as_it_is():
    window = Window(after=None)
    assert not browser.maximize(window)
    assert window.clock == browser.MAXIMIZE_WAIT_MS


def test_a_shown_browser_is_maximized_before_it_is_used_and_a_hidden_one_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    monkeypatch.setattr(browser.humanbrowser, "launch", lambda profile, **kw: NoChrome())
    shared = browser.Browser()
    shared._playwright = NoChrome()
    assert shared.page(headed=True).asked == ["maximized"]
    assert shared.page(headed=False).asked == []
    shared.close()


class NoChrome:
    """Stands in for humanbrowser's session: a Chrome that is there, without starting one."""
    def __init__(self):
        self.browser = self

    def new_browser_cdp_session(self):
        return self

    def send(self, *args):
        pass

    def alive(self):
        return True

    def new_page(self):
        return Window()

    def close(self):
        pass

    def stop(self):  # as Playwright's
        pass


def test_a_window_that_would_not_open_is_remembered_until_the_browser_closes(tmp_path, monkeypatch):
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    locked = [True]

    def launch(profile, *, headed, **kw):
        if headed and locked[0]:
            raise StartFailed("Chrome did not open its DevTools port in 15 seconds.")
        return NoChrome()
    monkeypatch.setattr(browser.humanbrowser, "launch", launch)
    shared = browser.Browser()
    shared._playwright = NoChrome()
    assert not shared.no_window
    with pytest.raises(StartFailed):
        shared.page(headed=True)
    assert shared.no_window
    shared.page(headed=False)
    assert shared.no_window  # a hidden one says nothing about the desktop
    locked[0] = False
    shared.page(headed=True)
    assert not shared.no_window  # you unlocked it, and watched
    locked[0] = True
    shared._session = None
    with pytest.raises(StartFailed):
        shared.page(headed=True)
    shared.close()
    assert not shared.no_window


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


@pytest.mark.parametrize("text", ["הגש מועמדות", "להגשת מועמדות", "Apply for this job"])
def test_generic_finds_these_submit_buttons(page, text):
    from backend.apply.sites import GENERIC
    page.set_content(f"<form><label for=e>Email</label><input id=e><button type=submit>{text}</button></form>")
    assert GENERIC.submit_button(page.main_frame).count() == 1


def test_generic_finds_a_submit_button_with_an_icon_glyph_after_its_text(page):
    """IBI's arrow is a character of an icon font, added by CSS, so it is part of the button's name."""
    from backend.apply.sites import GENERIC
    page.set_content('<style>.btn-arrow::after { content: "\\e907"; }</style><form><label for=e>Email</label>'
                     '<input id=e><button type=submit class=btn-arrow><span> להגשת מועמדות </span></button></form>')
    assert GENERIC.submit_button(page.main_frame).count() == 1


@pytest.mark.parametrize("done", [
    '<form class="wpcf7-form sent"><div class="wpcf7-response-output">ההודעה נשלחה</div></form>',  # Contact Form 7
    '<form><div class="elementor-message elementor-message-success">Your submission was successful.</div></form>',
    '<div class="frm_message"><p>הפרטים התקבלו</p></div>',  # Formidable
])
def test_generic_sees_a_form_plugin_confirm_the_send(page, done):
    from backend.apply.sites import GENERIC
    page.set_content(done)
    assert GENERIC.outcome(page) == "confirmed"


def test_generic_enters_a_code(page):
    from backend.apply.sites import GENERIC
    page.set_content("<p>We sent a code to your email.</p><label for=c>Verification code</label><input id=c>"
                     "<button type=submit onclick=\"document.body.innerHTML = document.getElementById('c').value"
                     " === '123456' ? '<p>Thank you for applying</p>' : '<p role=alert>Wrong code</p>'\">Submit</button>")
    GENERIC.enter_code(page, "123456")
    assert GENERIC.outcome(page) == "confirmed"


def test_greenhouse_questions_on_the_page(page, monkeypatch):
    import json
    from backend.apply.sites import greenhouse
    api = json.loads((FORM.parent / "greenhouse_questions.json").read_text())
    monkeypatch.setattr(greenhouse, "http_get", lambda url: api)
    page.route("**/*", lambda route: route.abort())
    page.set_content((FORM.parent / "greenhouse.html").read_text())
    recipe = greenhouse.Greenhouse()
    questions = recipe.questions(page.main_frame, "https://job-boards.greenhouse.io/via/jobs/8962791002")
    assert [(q["id"], q["name"], q["label"][:40], q["kind"], q["required"]) for q in questions] == [
        ("first_name", "first_name", "First Name", "text", True),
        ("last_name", "last_name", "Last Name", "text", True),
        ("email", "email", "Email", "text", True),
        ("country", "country", "Country", "choice", True),
        ("phone", "phone", "Phone", "text", True),
        ("candidate-location", "location", "Location (City)", "choice", True),
        ("resume", "resume", "Resume/CV", "file", True),
        ("cover_letter", "cover_letter", "Cover Letter", "file", False),
        ("question_39374263002", "question_39374263002", "LinkedIn Profile", "text", True),
        ("question_39374264002", "question_39374264002", "How did you hear about this job?", "text", True),
        ("question_39374265002", "question_39374265002", "In a few sentences, explain what appeals", "long_text", True),
        ("question_39374266002", "question_39374266002", "Will you now or in the future require vi", "yes_no", True),
        ("question_39374452002", "question_39374452002", "Are you currently based in Elmira (Chemu", "yes_no", True),
        ("gender", "gender", "Gender", "choice", False),
        ("hispanic_ethnicity", "hispanic_ethnicity", "Are you Hispanic/Latino?", "choice", False),
        ("veteran_status", "veteran_status", "Veteran Status", "choice", False),
    ]
    by_id = {q["id"]: q for q in questions}
    assert by_id["resume"]["accept"] == ".pdf,.doc,.docx,.txt,.rtf"
    assert by_id["gender"]["options"] == ["Decline To Self Identify", "Female", "Male"]
    assert page.locator(by_id["question_39374266002"]["locator"]).count() == 1
    assert recipe.submit_button(page.main_frame).count() == 1

    monkeypatch.setattr(greenhouse, "http_get", lambda url: (_ for _ in ()).throw(OSError("down")))
    assert len(recipe.questions(page.main_frame, "https://job-boards.greenhouse.io/via/jobs/8962791002")) > 16


SELF_ID_PAGE = """<form>
<label for=first_name>First Name</label><input id=first_name>
<label id=hispanic_ethnicity-label for=hispanic_ethnicity>Are you Hispanic/Latino?</label>
<input id=hispanic_ethnicity role=combobox aria-labelledby=hispanic_ethnicity-label><div id=menu></div>
</form>
<script>
const box = document.getElementById('hispanic_ethnicity'), menu = document.getElementById('menu');
box.addEventListener('click', () => menu.innerHTML = ['Yes', 'No', 'Decline To Self Identify']
  .map(o => `<div role=option>${o}</div>`).join(''));
box.addEventListener('keydown', e => { if (e.key === 'Escape') menu.innerHTML = ''; });
</script>"""


def test_greenhouse_reads_self_identification_options_by_opening_the_list(page, monkeypatch):
    """The US self-identification questions are often on the page only, and list their options once opened: they are
    read, so a bank answer that fits none of them (a race for "Hispanic/Latino?") is left out, not typed in."""
    from backend.apply.answers import resolve
    from backend.apply.sites import greenhouse
    api = {"questions": [{"label": "First Name", "required": True,
                          "fields": [{"name": "first_name", "type": "input_text"}]}]}
    monkeypatch.setattr(greenhouse, "http_get", lambda url: api)
    page.set_content(SELF_ID_PAGE)
    questions = greenhouse.Greenhouse().questions(page.main_frame, "https://job-boards.greenhouse.io/acme/jobs/1")
    asked = {q["id"]: q for q in questions}["hispanic_ethnicity"]
    assert asked["options"] == ["Yes", "No", "Decline To Self Identify"]
    assert page.locator("[role=option]").count() == 0  # the list is closed again
    race = {"key": "race", "label": "Race / ethnicity", "aliases": ["are you hispanic/latino"], "kind": "choice",
            "value": "Jewish", "source": "own", "confirmed": True, "questions": []}
    assert resolve([asked], [race], {})[0]["value"] == ""


def test_greenhouse_keeps_the_education_block(page, monkeypatch):
    """The API lists the education block only as a flag; its controls on the page are questions all the same."""
    from backend.apply.sites import greenhouse
    lists = {"degrees": ["Bachelor's Degree", "Other"], "disciplines": ["Computer Science", "Other"]}
    job = {"questions": [{"label": "First Name", "required": True,
                          "fields": [{"name": "first_name", "type": "input_text", "values": []}]}],
           "education": "education_required"}

    def api(url):
        kind = url.rsplit("/", 1)[1]
        return {"items": [{"id": 1, "text": t} for t in lists[kind]]} if kind in lists else job
    monkeypatch.setattr(greenhouse, "http_get", api)
    page.route("**/*", lambda route: route.abort())
    page.set_content((FORM.parent / "greenhouse_education.html").read_text())
    questions = greenhouse.Greenhouse().questions(page.main_frame, "https://job-boards.greenhouse.io/acme/jobs/1")
    assert [(q["id"], q["name"], q["label"], q["kind"], q["required"], q["options"]) for q in questions] == [
        ("first_name", "first_name", "First Name", "text", True, []),
        ("school--0", "school", "School", "choice", True, []),
        ("degree--0", "degree", "Degree", "choice", True, lists["degrees"]),
        ("discipline--0", "discipline", "Discipline", "choice", True, lists["disciplines"]),
        ("start-year--0", "start-year", "Start date year", "number", False, []),
        ("end-year--0", "end-year", "End date year", "number", False, []),
    ]
    assert page.locator(questions[2]["locator"]).count() == 1


def test_greenhouse_finds_the_form_embedded_on_a_company_page(page, monkeypatch):
    import time
    from backend.apply.sites import greenhouse
    form_html = (FORM.parent / "greenhouse.html").read_text()

    def serve(route):
        url = route.request.url
        if url.startswith("https://www.example.com/careers/"):
            route.fulfill(content_type="text/html", body='<h1>Engineer</h1><p>About the role</p><iframe id=grnhse_iframe '
                          'src="https://job-boards.greenhouse.io/embed/job_app?for=via&token=1"></iframe>')
        elif url.startswith("https://job-boards.greenhouse.io/embed/"):
            route.fulfill(content_type="text/html", body=form_html)
        else:
            route.abort()
    page.route("**/*", serve)
    start = time.monotonic()
    frame = greenhouse.Greenhouse().open(page, "https://www.example.com/careers/1?gh_jid=8962791002")
    assert frame.url.startswith("https://job-boards.greenhouse.io/embed/")
    assert time.monotonic() - start < 5  # found in the iframe, not after waiting out the page


def test_greenhouse_sees_the_confirmation_inside_the_iframe(page):
    from backend.apply.sites import greenhouse
    page.route("https://www.example.com/**", lambda route: route.fulfill(
        content_type="text/html", body='<iframe src="https://job-boards.greenhouse.io/embed/job_app/confirmation?for=via">'))
    page.route("https://job-boards.greenhouse.io/**", lambda route: route.fulfill(content_type="text/html", body="<p>Done</p>"))
    page.goto("https://www.example.com/careers/1")
    assert greenhouse.Greenhouse().outcome(page) == "confirmed"


def test_comeet_opens_the_form_behind_apply_and_reads_it(page):
    from backend.apply.sites import comeet
    # the one rule of Comeet's stylesheet (not saved with the page) that matters: the phone's country list is closed
    form_html = "<style>.iti__hide{display:none}</style>" + (FORM.parent / "comeet.html").read_text()
    posting = ('<h1>Program Manager</h1><button id=apply>Apply for this job</button><div id=box></div><script>'
               'document.getElementById("apply").onclick = () => { document.getElementById("apply").remove(); '
               'document.getElementById("box").innerHTML = \'<iframe style="width:600px;height:1500px" '
               'src="https://www.comeet.co/jobs/59.004/FF.476/apply?token=1"></iframe>\'; };</script>')

    def serve(route):
        url = route.request.url
        if url.startswith("https://www.comeet.com/jobs/"):
            route.fulfill(content_type="text/html", body=posting)
        elif url.startswith("https://www.comeet.co/jobs/"):
            route.fulfill(content_type="text/html", body=form_html)
        else:
            route.abort()
    page.route("**/*", serve)
    recipe = comeet.Comeet()
    url = "https://www.comeet.com/jobs/port/59.004/program-manager-marketing/FF.476"
    frame = recipe.open(page, url)
    assert frame.url.startswith("https://www.comeet.co/jobs/59.004/FF.476/apply")
    questions = recipe.questions(frame, url)
    assert [(q["id"], q["kind"], q["required"]) for q in questions] == [
        ("firstName", "text", True), ("lastName", "text", True), ("email", "text", True), ("phone", "text", True),
        ("cv", "file", True), ("websiteUrl", "text", False), ("coverLetter", "file", False),
        ("portfolio", "file", False), ("comment", "long_text", False),
        ("Please share a link to your LinkedIn profile", "text", True),
        ("q11580_1766916640810", "choice", True),
    ]
    assert questions[-1]["options"] == ["Yes", "No"] and questions[0]["label"] == "First name"
    assert recipe.submit_button(frame).count() == 1


COMEET_JOB = "https://www.comeet.com/jobs/port/59.004/program-manager-marketing/FF.476"


def test_a_closed_comeet_job_says_so_and_is_not_looked_at_any_further(page):
    from backend.apply.sites import comeet
    company = "https://www.comeet.com/jobs/port/59.004"  # where a closed job's link leads: its company's list
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="<h1>Jobs at Port</h1>")
               if route.request.url == company else route.fulfill(status=302, headers={"location": company}))
    with pytest.raises(browser.DeadEnd, match="no longer posted"):
        comeet.Comeet().open(page, COMEET_JOB)


GOTFRIENDS_JOB = "https://www.gotfriends.co.il/jobslobby/software/web/143750/"
GOTFRIENDS_STATE = """() => {
  const form = document.getElementById("CvFormGlobal"), file = form.querySelector("[name=fileCV]");
  return {job: form.querySelector("#jobId").value, file: file.files.length ? file.files[0].name : "",
          agree: form.querySelector("#agree_checkN").checked,
          marketing: form.querySelector("#marketing_checkN").checked,
          website: form.querySelector("[name=Website]").value};
}"""


def _gotfriends(page, body: str) -> None:
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=body)
               if route.request.url.startswith("https://www.gotfriends.co.il/") else route.abort())


def test_gotfriends_sends_the_resume_through_the_cv_dialog_ticking_only_consent(page, tmp_path):
    from backend.apply.sites import gotfriends
    _gotfriends(page, (FORM.parent / "gotfriends.html").read_text())
    recipe = gotfriends.GotFriends()
    frame = recipe.open(page, GOTFRIENDS_JOB)
    assert frame.locator("#CvFormGlobal").is_visible()
    questions = recipe.questions(frame, GOTFRIENDS_JOB)
    resume = tmp_path / "Lior Masturov - Junior Developer.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    recipe.fill(frame, questions, [{"qid": "resume", "value": "{{resume}}", "source": "file"}], {"{{resume}}": resume})
    assert frame.evaluate(GOTFRIENDS_STATE) == {"job": "18826", "file": resume.name, "agree": True,
                                                "marketing": False, "website": ""}
    assert recipe.submit_button(frame).count() == 1


def test_gotfriends_without_the_send_cv_button_fails_plainly(page, monkeypatch):
    from backend.apply.browser import FillError
    from backend.apply.sites import gotfriends
    monkeypatch.setattr(gotfriends, "DIALOG_WAIT_MS", 1000)
    _gotfriends(page, "<h1>המשרה אינה פעילה</h1>")
    with pytest.raises(FillError, match="send-CV dialog"):
        gotfriends.GotFriends().open(page, GOTFRIENDS_JOB)


# the site's cookie notice: a bar over the bottom of the window, above the dialog; a click outside the dialog's box
# (as closing the notice is) closes the dialog
GOTFRIENDS_COOKIES = """<div id=cookieBanner style="position:fixed;bottom:0;left:0;right:0;height:60%;background:#fff;z-index:99">
  הצהרת שימוש בעוגיות (Cookies) <a id=rejectAll role=button tabindex=0>דחה הכל</a>
  <a id=acceptAllBtn role=button tabindex=0>אישור</a></div><script>
  for (const b of document.querySelectorAll("#cookieBanner a")) b.addEventListener("click", () => {
    window.consent = b.id; document.getElementById("cookieBanner").style.display = "none";
    document.getElementById("lightbox").style.display = "none"; });
</script>"""


def test_gotfriends_closes_the_cookie_notice_before_opening_the_dialog(page):
    from backend.apply.sites import gotfriends
    _gotfriends(page, (FORM.parent / "gotfriends.html").read_text().replace("</body>", GOTFRIENDS_COOKIES + "</body>"))
    recipe = gotfriends.GotFriends()
    frame = recipe.open(page, GOTFRIENDS_JOB)
    assert page.evaluate("window.consent") == "rejectAll" and not page.locator("#cookieBanner").is_visible()
    assert recipe.submit_button(frame).is_visible()


def test_gotfriends_thank_you_page_is_the_confirmation(page):
    from backend.apply.sites import gotfriends
    _gotfriends(page, "<img class=thanksImage src=x>")  # it thanks you in a picture: there are no words to match
    page.goto(GOTFRIENDS_JOB)
    assert gotfriends.GotFriends().outcome(page) == ""
    page.goto("https://www.gotfriends.co.il/thanksforcv/?p=143750&app=1")
    assert gotfriends.GotFriends().outcome(page) == "confirmed"


def test_a_submit_button_that_is_not_showing_was_not_sent(page):
    from backend.apply.sites import gotfriends
    _gotfriends(page, (FORM.parent / "gotfriends.html").read_text())
    page.goto(GOTFRIENDS_JOB)  # the dialog holding it is closed
    with pytest.raises(browser.NotSent, match="isn't showing"):
        gotfriends.GotFriends().submit(page.main_frame)


def test_a_greyed_out_submit_is_never_clicked(page):
    from backend.apply.sites.generic import Generic
    page.set_content('<form><label for=n>Name</label><input id=n><label for=e>Email</label><input id=e>'
                     '<button type=submit disabled onclick="window.sent = true">Submit</button></form>')
    with pytest.raises(browser.NotSent, match="greyed out"):
        Generic().submit(page.main_frame)
    assert page.evaluate("window.sent") is None


WD_JOB = "https://acme.wd5.myworkdayjobs.com/External/job/Tel-Aviv/Dev_R1"
# Workday's "Apply Manually" on its first step: the ways to sign in, then the email and password once one is picked
WD_SIGN_IN = """<div data-automation-id=applyFlowPage><h2>Sign In</h2><div id=step>
  <button>Sign in with Google</button><button data-automation-id=SignInWithEmailButton>Sign in with email</button>
</div></div><script>
  document.querySelector("[data-automation-id=SignInWithEmailButton]").addEventListener("click", () => {
    document.getElementById("step").innerHTML = '<label for=e>Email Address</label>'
      + '<input id=e data-automation-id=email>'
      + '<label for=p>Password</label><input id=p type=password data-automation-id=password>';
  });
</script>"""
WD_SIGNED_IN = """<div data-automation-id=applyFlowPage><h2>My Information</h2>
  <div data-automation-id=formField-legalName--firstName data-fkit-id=name--legalName--firstName>
  <label for=g><span>Given Name(s)<abbr>*</abbr></span></label><input id=g type=text></div>
  <button data-automation-id=pageFooterNextButton>Save and Continue</button></div>"""
# signed in with Google already: its button leads straight to the application
WD_GOOGLE = """<div data-automation-id=applyFlowPage><div id=step>
  <button data-automation-id=GoogleSignInButton>Sign in with Google</button>
  <button data-automation-id=SignInWithEmailButton>Sign in with email</button></div></div><script>
  document.querySelector("[data-automation-id=GoogleSignInButton]").addEventListener("click", () => {
    document.getElementById("step").innerHTML = '<div data-automation-id=formField-city data-fkit-id=address--city>'
      + '<label for=c>City</label><input id=c type=text></div>'
      + '<button data-automation-id=pageFooterNextButton>Save and Continue</button>';
  });
</script>"""
WD_FORM = Path(__file__).parent / "fixtures" / "apply" / "workday.html"


WD_ACCOUNT = '<button data-automation-id=utilityButtonAccountTasksMenu>Account</button>'  # the header, signed in
WD_POSTING = "<div data-automation-id=jobPostingPage><h2>Dev</h2><a data-automation-id=adventureButton>Apply</a></div>"
WD_SIGN_IN_FORM = """<form data-automation-id=signInFormo onsubmit="return false">
  <div data-automation-id=formField-email><label for=se>Email Address<abbr>*</abbr></label><input id=se type=text></div>
  <div data-automation-id=formField-password><label for=sp>Password<abbr>*</abbr></label><input id=sp type=password></div>
  <button type=submit data-automation-id=signInSubmitButton>Sign In</button></form>"""
WD_WAYS = """<button data-automation-id=GoogleSignInButton>Sign in with Google</button>
  <button data-automation-id=SignInWithEmailButton>Sign in with email</button>"""
# "Create Account/Sign In", the application's first step at Motorola: making an account, with signing in behind a link
WD_CREATE_FIRST = """<div data-automation-id=applyFlowPage><div id=step>
  <div data-automation-id=formField-email><label for=e>Email Address<abbr>*</abbr></label><input id=e type=text></div>
  <div data-automation-id=formField-password><label for=p>Password<abbr>*</abbr></label><input id=p type=password></div>
  <div data-automation-id=formField-verifyPassword><label for=v>Verify New Password<abbr>*</abbr></label>
    <input id=v type=password></div>
  <button data-automation-id=createAccountSubmitButton onclick="window.made = true">Create Account</button>
  <button data-automation-id=signInLink>Sign In</button></div></div><script>
  document.querySelector("[data-automation-id=signInLink]").addEventListener("click", () => {
    document.getElementById("step").innerHTML = `%s`; });
</script>""" % WD_SIGN_IN_FORM


def _wd_job_page(popup: str) -> str:
    """The job's own page, signed out: its header's Sign In opens `popup`. Google signs in at once; the email button
    goes on to the email form."""
    return """<button data-automation-id=utilityButtonSignIn>Sign In</button>
%s
<div id=popup data-automation-id=popUpDialog></div><script>
  const popup = document.getElementById("popup"), header = document.querySelector("[data-automation-id=utilityButtonSignIn]");
  header.addEventListener("click", () => { popup.innerHTML = `%s`; });
  popup.addEventListener("click", (e) => {
    const way = e.target.dataset.automationId;
    if (way === "SignInWithEmailButton") popup.innerHTML = `%s`;
    if (way === "GoogleSignInButton") { popup.innerHTML = ""; header.outerHTML = '%s'; }
  });
</script>""" % (WD_POSTING, popup, WD_SIGN_IN_FORM, WD_ACCOUNT)


def _workday(page, body, job=WD_ACCOUNT + WD_POSTING):
    """Workday with `body` as the job's application and `job` as its own page; the addresses opened, in order."""
    pages, opened = {WD_JOB: job, WD_JOB + "/apply/applyManually": body}, []

    def serve(route):
        if route.request.url not in pages:
            return route.abort()
        opened.append(route.request.url.removeprefix(WD_JOB))
        route.fulfill(content_type="text/html", body=pages[route.request.url])
    page.route("**/*", serve)
    return opened


@pytest.mark.parametrize("popup", [WD_SIGN_IN_FORM, WD_WAYS.split("\n")[1]], ids=["email form", "email button"])
def test_workday_asks_for_your_sign_in_on_the_jobs_page_before_applying(page, popup):
    from backend.apply.sites import workday
    opened = _workday(page, WD_SIGNED_IN, _wd_job_page(popup))
    recipe = workday.Workday()
    frame = recipe.open(page, recipe.form_url(WD_JOB))
    assert opened == [""] and browser.detect_challenge(page) == "login"
    assert page.locator("input[type=password]").count() == 1  # what signin.py needs to press Sign in
    page.evaluate("document.getElementById('popup').innerHTML = ''")  # signed in
    assert [q["name"] for q in recipe.questions(frame, WD_JOB)] == ["legalName--firstName"]
    assert [q["name"] for q in recipe.questions(frame, WD_JOB)] == ["legalName--firstName"]
    assert opened == ["", "/apply/applyManually"]  # gone to once


def test_workday_signs_in_with_google_from_the_jobs_page_when_offered(page):
    from backend.apply.sites import workday
    opened = _workday(page, WD_SIGNED_IN, _wd_job_page(WD_WAYS))
    recipe = workday.Workday()
    frame = recipe.open(page, recipe.form_url(WD_JOB))
    assert opened == ["", "/apply/applyManually"] and browser.detect_challenge(page) == ""
    assert [q["name"] for q in recipe.questions(frame, WD_JOB)] == ["legalName--firstName"]


def test_workday_never_takes_making_an_account_for_the_application(page, monkeypatch):
    from backend.apply.sites import workday
    monkeypatch.setattr(workday, "FLOW_WAIT_MS", 2000)
    _workday(page, WD_CREATE_FIRST, job=WD_POSTING)  # no Sign In in the header
    recipe = workday.Workday()
    frame = recipe.open(page, recipe.form_url(WD_JOB))
    assert browser.detect_challenge(page) == "login" and page.locator("input[type=password]").count() == 1
    assert recipe.questions(frame, WD_JOB) == [] and page.evaluate("window.made") is None


@pytest.mark.parametrize("where", ["job", "application"])
def test_a_closed_workday_job_says_so_at_once(page, where):
    from backend.apply.sites import workday
    box = {"job": "errorContainer", "application": "invalid-content"}[where]
    gone = f"<div data-automation-id={box}><span>The page you are looking for doesn't exist.</span></div>"
    _workday(page, gone, _wd_job_page(WD_SIGN_IN_FORM) if where == "application" else gone)
    recipe = workday.Workday()
    began = time.monotonic()
    with pytest.raises(browser.DeadEnd, match="no longer posted"):
        recipe.questions(recipe.open(page, recipe.form_url(WD_JOB)), WD_JOB)
    assert time.monotonic() - began < 10


def test_workday_opens_the_email_sign_in_so_you_are_asked_to_sign_in(page):
    from backend.apply.sites import workday
    _workday(page, WD_SIGN_IN)
    recipe = workday.Workday()
    recipe.open(page, recipe.form_url(WD_JOB))
    assert browser.detect_challenge(page) == "login"


# some companies' "Sign in with email" opens on making an account, with signing in behind a link
WD_CREATE = """<div data-automation-id=applyFlowPage><div id=step><button data-automation-id=SignInWithEmailButton>Sign in with email</button>
</div></div><script>
  const step = document.getElementById("step");
  step.firstElementChild.addEventListener("click", () => {
    step.innerHTML = '<input type=password id=p><input type=password id=v><button data-automation-id=signInLink>Sign In</button>';
    step.lastElementChild.addEventListener("click", () => { step.innerHTML = '<input type=password id=p>'; });
  });
</script>"""


def test_workday_goes_from_making_an_account_to_signing_in(page):
    from backend.apply.sites import workday
    _workday(page, WD_CREATE)
    recipe = workday.Workday()
    recipe.open(page, recipe.form_url(WD_JOB))
    assert browser.detect_challenge(page) == "login" and page.locator("input[type=password]").count() == 1


def test_workday_signed_in_goes_straight_to_the_form(page):
    from backend.apply.sites import workday
    _workday(page, WD_SIGNED_IN)
    recipe = workday.Workday()
    frame = recipe.open(page, recipe.form_url(WD_JOB))
    assert browser.detect_challenge(page) == ""
    assert [(q["label"], q["name"], q["required"]) for q in recipe.questions(frame, WD_JOB)] == [
        ("Given Name(s)", "legalName--firstName", True)]


def test_workday_waits_for_the_application_to_load_after_signing_in(page):
    from backend.apply.sites import workday
    # just signed in: a blank page while Workday loads the application's first step
    later = json.dumps(WD_SIGNED_IN)
    _workday(page, f"<body></body><script>setTimeout(() => {{ document.body.innerHTML = {later}; }}, 1000)</script>")
    page.goto(WD_JOB + "/apply/applyManually")
    recipe = workday.Workday()
    assert [q["name"] for q in recipe.questions(page.main_frame, WD_JOB)] == ["legalName--firstName"]


def test_workday_signs_in_with_google_when_offered(page):
    from backend.apply.sites import workday
    _workday(page, WD_GOOGLE)
    recipe = workday.Workday()
    frame = recipe.open(page, recipe.form_url(WD_JOB))
    assert browser.detect_challenge(page) == ""
    assert [q["label"] for q in recipe.questions(frame, WD_JOB)] == ["City"]


def _answers(questions, **values):
    by_name = {q["name"]: q["id"] for q in questions}
    return [{"qid": by_name[name], "value": value} for name, value in values.items()]


def test_workday_reads_fills_and_walks_its_steps_to_submit(page, tmp_path):
    from backend.apply.sites import workday
    _workday(page, WD_FORM.read_text())
    recipe = workday.Workday()
    frame = recipe.open(page, recipe.form_url(WD_JOB))

    asked = recipe.questions(frame, WD_JOB)
    assert [(q["name"], q["widget"], q["required"]) for q in asked] == [
        ("source", "prompt", True), ("candidateIsPreviousWorker", "radio", True),
        ("legalName--firstName", "text", True), ("phoneType", "list", True),
        ("countryPhoneCode", "prompt", False),  # it already holds Israel: nothing to ask
        ("phoneNumber", "text", True)]
    by_name = {q["name"]: q for q in asked}
    assert by_name["candidateIsPreviousWorker"]["options"] == ["Yes", "No"]
    assert by_name["phoneType"]["options"] == ["Home", "Home Cellular"]  # read by opening it; Select One left out
    recipe.fill(frame, asked, _answers(asked, source="LinkedIn", candidateIsPreviousWorker="No",
                                       **{"legalName--firstName": "Dana"}, phoneType="Home Cellular",
                                       phoneNumber="+972-52-123-4567"), {})
    assert page.locator("[data-fkit-id='source--source'] [data-automation-id=selectedItem]").inner_text() == "Linkedin Jobs"
    assert page.locator("#ptype").inner_text() == "Home Cellular"
    assert page.input_value("#phone") == "521234567"  # the code the picker holds is left out
    assert page.locator("#pw2").is_checked()
    with pytest.raises(browser.FillError, match="No option “Monster”"):
        recipe.fill(frame, asked, _answers(asked, source="Monster"), {})
    assert recipe.next_page(frame)

    asked = recipe.questions(frame, WD_JOB)
    assert [(q["name"], q["label"], q["widget"], q["required"]) for q in asked] == [
        ("gender", "Self-Identification of Gender", "list", True),  # "Please Select One" gives way to its section
        ("firstYearAttended", "From", "date", False),
        ("attachments", "Upload a file (5MB max)", "file", False),  # an earlier upload is there
        ("acceptTermsAndAgreements", "I agree to the Terms and the Applicant Privacy Policy.", "check", True)]
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4")
    recipe.fill(frame, asked, _answers(asked, gender="Decline to State", firstYearAttended="2022-06",
                                       attachments="{{resume}}"), {"{{resume}}": cv})
    assert page.locator("#gender").inner_text() == "Decline to State"
    assert [page.input_value(f"[data-automation-id=dateSection{p}-input]") for p in ("Month", "Year")] == ["06", "2022"]
    assert page.locator("[data-automation-id=file-upload-item-name]").all_inner_texts() == ["cv.pdf"]  # replaced
    with pytest.raises(browser.FillError, match="Field and Value required"):
        recipe.next_page(frame)  # the required box is still unticked
    recipe.fill(frame, asked, _answers(asked, acceptTermsAndAgreements="Yes"), {})
    assert recipe.next_page(frame)

    assert recipe.questions(frame, WD_JOB) == []  # Review
    assert not recipe.next_page(frame) and recipe.submit_button(frame).count() == 1
    assert recipe.outcome(page) == ""
    recipe.submit(frame)
    page.wait_for_selector("text=Application Submitted")
    assert recipe.outcome(page) == "confirmed"


def _workday_source(page, tree: str) -> tuple:
    """Workday's first step, whose "How did you hear about us?" finds only what is in `tree`."""
    from backend.apply.sites import workday
    _workday(page, WD_FORM.read_text().replace("Linkedin Jobs|Indeed|NVIDIA.COM", tree))
    recipe = workday.Workday()
    frame = recipe.open(page, recipe.form_url(WD_JOB))
    asked = recipe.questions(frame, WD_JOB)
    answers = [dict(a, source="bank", known=True) for a in _answers(asked, source="Company website")]
    return recipe, frame, asked, answers


def test_workday_takes_a_near_match_and_says_it_is_not_your_answer(page):
    recipe, frame, asked, answers = _workday_source(page, "Motorola Careers Website|Indeed")
    recipe.fill(frame, asked, answers, {})
    assert page.locator("[data-fkit-id='source--source'] [data-automation-id=selectedItem]").inner_text() == \
        "Motorola Careers Website"
    assert [(a["value"], a["source"], a["known"]) for a in answers] == [("Motorola Careers Website", "guessed", False)]


def test_workday_keeps_your_answer_when_the_site_words_it_as_you_do(page):
    recipe, frame, asked, answers = _workday_source(page, "Company Website|Indeed")
    recipe.fill(frame, asked, answers, {})
    assert [(a["value"], a["known"]) for a in answers] == [("Company website", True)]


SF_JOB = "https://careers.quality-ai.com/job/Petach-_-Tikva-24477-Manual-QA-Tester/62327144/"
SF_FORM = "https://career44.sapsf.com/careers?company=qualitesti"
# the job page's Apply now menu (its first option applies; LinkedIn is the other), as on Quality's site
SF_PAGE = """<h1>24477 - Junior Manual QA Tester</h1><div class="btn-group btn-social btn-social-apply">
  <button class="btn btn-primary dropdown-toggle" data-toggle=dropdown aria-label="Apply now">Apply now</button>
  <ul class=dropdown-menu style="display:none">
    <li><a role=menuitem href="#" id=applyOption-top-manual class=applyOption data-idx=0>Apply Now</a></li>
    <li><a role=menuitem href="#" class=applyOption data-idx=1>Start applying with LinkedIn</a></li></ul></div>
<script>
  document.querySelector(".dropdown-toggle").addEventListener("click", () => {
    document.querySelector(".dropdown-menu").style.display = "block"; });
  document.getElementById("applyOption-top-manual").addEventListener("click", (e) => {
    e.preventDefault(); location.href = "%s"; });
</script>""" % SF_FORM
# SuccessFactors' application when you are not signed in: make an account (a password), with a captcha
SF_ACCOUNT = """<h2>Career Opportunities: 24477 - Junior Manual QA Tester</h2>
<p>Already a registered user? <a href="javascript:void(0)">Please sign in</a></p>
<label for=u>Email Address: *</label><input id=u><label for=w>Choose Password: *</label><input id=w type=password>
<div class="cf-turnstile" style="width:300px;height:65px"></div>"""


def test_successfactors_applies_through_the_apply_now_menu_and_asks_you_to_sign_in(page):
    from backend.apply.sites import successfactors
    pages = {SF_JOB: SF_PAGE, SF_FORM: SF_ACCOUNT}
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=pages[route.request.url])
               if route.request.url in pages else route.abort())
    successfactors.SuccessFactors().open(page, SF_JOB)
    assert page.url == SF_FORM and browser.detect_challenge(page) == "login"


SF_PORTAL = "https://career44.sapsf.com/portalcareer"
SF_APPLICATION = SF_PORTAL + "?career_ns=job_application&career_job_req_id=12683"
# "View profile", once per screen size (one of them shows), leads to a sign-in form with one password box
SF_WIDGET = "".join(f"""<div class=profileWidget style="display:%s"><a href="{SF_FORM}&profile">View profile</a></div>"""
                    % display for display in ("none", "block", "none"))
SF_SIGN_IN = f"""<h1>Career Opportunities: Sign In</h1><label for=username>Email Address:</label><input id=username>
<label for=password>Password:</label><input id=password type=password>
<button type=button onclick="location.href = '{SF_PORTAL}'">Sign In</button>"""
# signed out, Apply leads to making an account: its button has the application's id
SF_NEW_ACCOUNT = """<label for=fbclc_userName>Email Address:</label><input id=fbclc_userName>
<label for=fbclc_pwd>Choose Password:</label><input id=fbclc_pwd type=password>
<label for=fbclc_pwdConf>Retype Password:</label><input id=fbclc_pwdConf type=password>
<label for=fbclc_fName>First Name:</label><input id=fbclc_fName>
<button type=submit id=fbqa_apply>Apply</button>"""
SF_SIGNED_IN = FORM.parent / "successfactors.html"


def _successfactors(page, job=SF_WIDGET + SF_PAGE, keeps=True):
    """A SuccessFactors career site: its Apply leads to the application once you signed in (and the site `keeps` it).
    The addresses opened, in order."""
    opened = []

    def serve(route):
        url = route.request.url
        signed_in = keeps and SF_PORTAL in opened
        bodies = {SF_JOB: job, SF_FORM + "&profile": SF_SIGN_IN, SF_PORTAL: "<h1>My Profile</h1><input id=search>",
                  SF_FORM: f"<script>location.href = '{SF_APPLICATION}'</script>" if signed_in else SF_NEW_ACCOUNT,
                  SF_APPLICATION: SF_SIGNED_IN.read_text() if signed_in else SF_NEW_ACCOUNT}
        if url not in bodies:
            return route.abort()
        opened.append(url)
        route.fulfill(content_type="text/html", body=bodies[url])
    page.route("**/*", serve)
    return opened


def test_successfactors_signs_in_through_view_profile_before_it_applies(page):
    from backend.apply.sites import successfactors
    opened = _successfactors(page)
    recipe = successfactors.SuccessFactors()
    frame = recipe.open(page, SF_JOB)
    assert opened == [SF_JOB, SF_FORM + "&profile"] and browser.detect_challenge(page) == "login"
    assert page.locator("input[type=password]").count() == 1  # what signin.py needs to press Sign in
    page.get_by_role("button", name="Sign In").click()
    page.wait_for_url(SF_PORTAL)
    labels = [q["label"] for q in recipe.questions(frame, SF_JOB)]
    assert page.url == SF_APPLICATION and labels[:3] == ["Resume", "First Name", "Last Name"]
    assert [q["label"] for q in recipe.questions(frame, SF_JOB)] == labels and opened.count(SF_JOB) == 2  # not again


def test_successfactors_never_takes_making_an_account_for_the_application(page):
    from backend.apply.sites import successfactors
    _successfactors(page, keeps=False)
    recipe = successfactors.SuccessFactors()
    frame = recipe.open(page, SF_JOB)
    page.goto(SF_PORTAL)
    with pytest.raises(browser.FillError, match="sign in"):
        recipe.questions(frame, SF_JOB)
    assert page.locator("#fbclc_fName").input_value() == ""


def test_successfactors_replaces_the_last_applications_cv_and_picks_from_its_list(page, tmp_path, monkeypatch):
    from backend.apply.sites import successfactors
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.goto(SF_SIGNED_IN.as_uri())
    recipe, frame = successfactors.SuccessFactors(), page.main_frame
    questions = recipe.questions(frame, SF_JOB)
    assert [(q["id"], q["kind"], q["required"]) for q in questions] == [
        ("resume", "file", True), ("tor__ffirstName", "text", False), ("tor__flastName", "text", False),
        ("tor__fcontactEmail", "text", False), ("picklist_candidateSource", "choice", True)]
    assert questions[-1]["options"] == ["Agency", "Job Portal - LinkedIn", "Qualitest Website"]
    cv = tmp_path / "Dana_Levi_CV_Test_Automation.pdf"
    cv.write_bytes(b"%PDF-1.4")
    answers = {"resume": "{{resume}}", "tor__fcontactEmail": "dana@example.com",
               "picklist_candidateSource": "Qualitest Website"}
    recipe.fill(frame, questions, [{"qid": k, "value": v} for k, v in answers.items()], {"{{resume}}": cv})
    assert page.evaluate("""() => [document.getElementById("39:_attachDownloadLabelLink").textContent,
      document.getElementById("tor__fcontactEmail").value, document.getElementById("tor__fcandidateSource").value]""") == [
        cv.name, "dana@example.com", "10:item3"]
    assert recipe.errors(frame) == []  # "File is uploaded successfully" is an alert too
    assert recipe.submit_button(frame).inner_text() == "Apply" and page.evaluate("window.sent") is None


def test_successfactors_falls_back_on_the_generic_recipe_for_other_pages(page):
    from backend.apply.sites import successfactors
    url = "https://www.example.com/job/QA-Tester/62327144/"
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=FORM.read_text())
               if route.request.url == url else route.abort())
    recipe = successfactors.SuccessFactors()
    frame = recipe.open(page, url)
    assert len(recipe.questions(frame, url)) > 2


SR_JOB = "https://jobs.smartrecruiters.com/Acme/744000165016440"
SR_FORM = "https://jobs.smartrecruiters.com/oneclick-ui/company/Acme/publication/d1043f9e?dcr_ci=Acme"


def _smartrecruiters(page, job_page):
    pages = {SR_JOB: job_page, SR_FORM: (FORM.parent / "smartrecruiters.html").read_text()}
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=pages[route.request.url])
               if route.request.url in pages else route.abort())


SR_OPEN = f'<h1>Credit &amp; Collection Team Lead</h1><a id=st-apply href="{SR_FORM}">I\'m interested</a>'


def test_smartrecruiters_walks_its_two_pages_and_submits(page, tmp_path, monkeypatch):
    from backend.apply.sites import smartrecruiters
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    _smartrecruiters(page, SR_OPEN)
    recipe = smartrecruiters.SmartRecruiters()
    frame = recipe.open(page, SR_JOB)
    questions = recipe.questions(frame, SR_JOB)
    assert [(q["label"], q["kind"], q["required"]) for q in questions] == [
        ("First name", "text", True), ("Last name", "text", True), ("Email", "text", True),
        ("Confirm your email", "text", True), ("City", "choice", False), ("Phone number", "text", True),
        ("LinkedIn", "text", False), ("Let the company know about your interest working there", "long_text", False),
        ("Resume", "file", True)]  # not the country code (Israel's is set) nor the box that rewrites the form
    from backend.apply import bank
    from backend.apply.answers import resolve
    emails = resolve(questions[2:4], bank.seed(), {"basics": {"email": "dana@example.com"}})
    assert [(a["value"], a["field"]) for a in emails] == [("dana@example.com", "email")] * 2
    resume = tmp_path / "Dana Levi - Backend Dev.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    values = ["Dana", "Levi", "dana@example.com", "dana@example.com", "Tel Aviv", "050-1234567", "", "",
              "{{resume}}"]
    recipe.fill(frame, questions, [{"qid": q["id"], "value": v, "source": "file" if v == "{{resume}}" else "bank"}
                                   for q, v in zip(questions, values)], {"{{resume}}": resume})
    assert page.locator("spl-autocomplete input").input_value() == "Tel Aviv-Yafo, Israel"
    assert page.locator("spl-dropzone[data-test=resume-upload] input").evaluate("e => e.files[0].name") == resume.name

    assert recipe.next_page(frame)
    consents = recipe.questions(frame, SR_JOB)
    assert [(q["kind"], q["required"]) for q in consents] == [("checkbox", True), ("checkbox", False)]
    assert consents[1]["label"] == "Keep my data to contact me about future job opportunities"
    assert not recipe.next_page(frame)  # the last page: Submit, no Next
    recipe.submit(frame)
    assert recipe.outcome(page) == "confirmed"


def test_smartrecruiters_next_on_an_incomplete_page_says_what_is_missing(page, monkeypatch):
    from backend.apply.sites import smartrecruiters
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    monkeypatch.setattr(smartrecruiters, "PAGE_WAIT_MS", 1000)
    _smartrecruiters(page, SR_OPEN)
    recipe = smartrecruiters.SmartRecruiters()
    frame = recipe.open(page, SR_JOB)
    with pytest.raises(browser.FillError, match="Please attach your resume to complete this application"):
        recipe.next_page(frame)


def test_smartrecruiters_expired_job_fails_plainly(page):
    from backend.apply.sites import smartrecruiters
    _smartrecruiters(page, "<button id=st-apply disabled>Sorry, this job has expired</button>")
    with pytest.raises(browser.FillError, match="Sorry, this job has expired"):
        smartrecruiters.SmartRecruiters().open(page, SR_JOB)


def test_jobvite_puts_the_cv_in_through_the_resume_menu(page, tmp_path, monkeypatch):
    from backend.apply.sites import jobvite
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    url = "https://jobs.jobvite.com/varonis/job/oT09Bfwn/apply"
    page.route("**/*", lambda route: route.fulfill(content_type="text/html",
                                                   body=(FORM.parent / "jobvite.html").read_text())
               if route.request.url == url else route.abort())
    recipe = jobvite.Jobvite()
    frame = recipe.open(page, url)
    questions = recipe.questions(frame, url)
    assert [(q["label"], q["kind"]) for q in questions] == [
        ("First Name", "text"), ("Last Name", "text"), ("Email", "text"), ("Phone", "text"), ("Resume", "file")]
    resume = tmp_path / "Dana Levi - Pentester.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    values = ["Dana", "Levi", "dana@example.com", "050-1234567", "{{resume}}"]
    recipe.fill(frame, questions, [{"qid": q["id"], "value": v, "source": "bank"} for q, v in zip(questions, values)],
                {"{{resume}}": resume})
    assert page.evaluate("window.attached") == {"Resume": resume.name}
    assert page.locator("#jv-field-phone").input_value() == "050-1234567"
    assert recipe.submit_button(frame).inner_text() == "Send Application"


MATRIX_JOB = "https://www.matrix.co.il/jobs/%D7%9E%D7%A9%D7%A8%D7%94/sap-fi-ca-pscd/"


def test_matrix_sends_the_resume_through_the_quick_cv_popup(page, tmp_path, monkeypatch):
    from backend.apply.sites import matrix
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.route("**/*", lambda route: route.fulfill(content_type="text/html",
                                                   body=(FORM.parent / "matrix.html").read_text())
               if route.request.url.startswith("https://www.matrix.co.il/") else route.abort())
    recipe = matrix.Matrix()
    frame = recipe.open(page, MATRIX_JOB)
    assert frame.locator("#quick_cv_popup").is_visible()
    questions = recipe.questions(frame, MATRIX_JOB)
    assert [(q["label"], q["kind"]) for q in questions] == [
        ('כתובת דוא"ל:', "text"), ("קישור לפרופיל LinkedIn או תיק עבודות:", "text"), ("קורות חיים", "file")]
    resume = tmp_path / "cv.pdf"
    resume.write_bytes(b"%PDF")
    answers = [{"qid": questions[0]["id"], "value": "dana@example.com", "source": "bank"},
               {"qid": questions[1]["id"], "value": "", "source": "blank"},
               {"qid": "resume", "value": "{{resume}}", "source": "file"}]
    recipe.fill(frame, questions, answers, {"{{resume}}": resume})
    assert page.evaluate("""() => { const f = document.querySelector("#quick_cv_popup form");
      const value = (n) => f.querySelector(`[name='item_meta[${n}]']`).value;
      return [value(142), value(157), value(160), document.getElementById("file143_dropzone").dataset.file];
    }""") == ["dana@example.com", "80556", "", "cv.pdf"]
    assert recipe.submit_button(frame).count() == 1


EP_JOB = "https://www.entrypoint.co.il/en/careers#5712"


def _entrypoint(page):
    page.route("**/*", lambda route: route.fulfill(content_type="text/html",
                                                   body=(FORM.parent / "entrypoint.html").read_text())
               if route.request.url.startswith("https://www.entrypoint.co.il/") else route.abort())


def test_entrypoint_applies_through_the_jobs_own_dialog_not_the_newsletter(page, tmp_path, monkeypatch):
    from backend.apply.sites import entrypoint
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    _entrypoint(page)
    recipe, url = entrypoint.Entrypoint(), EP_JOB
    frame = recipe.open(page, url)
    assert "Role #5712" in frame.locator(entrypoint.DIALOG).inner_text()
    questions = recipe.questions(frame, url)
    assert [(q["kind"], q["required"]) for q in questions] == [
        ("text", True), ("text", True), ("text", True), ("text", True), ("file", False), ("checkbox", True)]
    assert [q["label"] for q in questions[:4]] == ["First name", "Last name", "Email", "Phone number"]
    assert questions[5]["label"].startswith("I have read the Privacy Policy")
    assert recipe.submit_button(frame).inner_text() == "Send CV"
    monkeypatch.setattr(entrypoint, "DIALOG_WAIT_MS", 1000)
    page.goto("about:blank")  # a run starts on a fresh page; going to another #role alone would not reload
    with pytest.raises(browser.FillError, match="5999"):
        recipe.open(page, "https://www.entrypoint.co.il/en/careers#5999")


def _entrypoint_filled(page, monkeypatch, tmp_path, phone="+972 52-123-4567"):
    """The runner's session on Entrypoint's dialog, every question answered."""
    from backend.apply.sites import entrypoint
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    monkeypatch.setattr(driver, "OUTCOME_WAIT", 1)
    _entrypoint(page)
    session = driver.PlaywrightSession(entrypoint.Entrypoint(), page, EP_JOB)
    questions = session.questions()
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4")
    values = ["Dana", "Levi", "dana@example.com", phone, "{{resume}}", "Yes"]
    session.fill(questions, [{"qid": q["id"], "value": v} for q, v in zip(questions, values)], {"{{resume}}": cv})
    return session


def test_entrypoint_types_the_phone_without_the_code_beside_it_and_a_closed_dialog_is_sent(page, tmp_path, monkeypatch):
    session = _entrypoint_filled(page, monkeypatch, tmp_path)
    assert page.locator("#career-phone").input_value() == "521234567"
    assert not session.already_sent()
    assert session.submit() == "confirmed" and session.errors == []


def test_entrypoint_says_why_its_form_was_refused(page, tmp_path, monkeypatch):
    session = _entrypoint_filled(page, monkeypatch, tmp_path)
    page.locator("#career-phone").fill("+1 5")
    assert session.submit() == "error"
    assert session.errors == ["Please enter a valid US or Israel phone number."]


AJ_JOB = "https://www.alljobs.co.il/Search/UploadSingle.aspx?JobID=8961586"
AJ_SIGNED_OUT = dict(STATUS="-1_false", SEND="CallRegisterOrLogin", PENCIL="CallRegisterOrLogin", WRAP="job-button-send")
AJ_SIGNED_IN = dict(STATUS="123_false", SEND="SendCV", PENCIL="ShowSendCVWithEdit", WRAP="job-button-send",
                    DIALOG="JobWithMail")


def _alljobs(page, **state):
    """AllJobs' job page in the given state (a later call changes it, as signing in does)."""
    body = (FORM.parent / "alljobs.html").read_text()
    for name, value in state.items():
        body = body.replace(name, value)
    page.unroute_all()
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=body)
               if route.request.url == AJ_JOB else route.abort())


def _alljobs_session(page, monkeypatch, **state):
    from backend.apply.sites import alljobs
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    monkeypatch.setattr(driver, "OUTCOME_WAIT", 1)
    _alljobs(page, **{**AJ_SIGNED_IN, **state})
    return driver.PlaywrightSession(alljobs.AllJobs(), page, AJ_JOB)


def test_alljobs_asks_you_to_sign_in_then_opens_the_form_that_can_be_edited(page, monkeypatch):
    session = _alljobs_session(page, monkeypatch, **AJ_SIGNED_OUT)
    assert session.challenge() == "login" and page.evaluate("window.log") == []
    _alljobs(page, **AJ_SIGNED_IN)
    page.reload()  # as the site does once you signed in
    assert session.challenge() == ""
    questions = session.questions()
    assert [(q["id"], q["label"], q["kind"], q["required"], q["options"]) for q in questions] == [
        ("resume", "קורות חיים", "file", True, []), ("jobq_71", "יש לך ניסיון ב-C#?", "choice", True, ["כן", "לא"]),
        ("jobq_72", "כמה שנות ניסיון?", "choice", True, ["1-3", "4+"])]
    assert page.evaluate("window.log") == ["ShowSendCVWithEdit"]  # never SendCV, which sends another CV right away


def test_alljobs_sends_the_jobs_own_cv_with_your_answers(page, tmp_path, monkeypatch):
    session = _alljobs_session(page, monkeypatch)
    cv = tmp_path / "Dana_Levi_CV.pdf"
    cv.write_bytes(b"%PDF-1.4")
    answers = {"resume": "{{resume}}", "jobq_71": "Yes", "jobq_72": "4+"}
    session.fill(session.questions(), [{"qid": k, "value": v} for k, v in answers.items()], {"{{resume}}": cv})
    assert page.locator("#txtFileNew").evaluate("(e) => e.files[0].name") == cv.name
    assert not page.locator("#job-user-cv-ddl").is_visible()  # the file chosen is what is sent, not the one kept there
    assert page.locator(".job-sendcv-qsrd-active").evaluate_all("(all) => all.map((e) => e.id)") == ["jobq_71_1", "jobq_72_6"]
    assert not session.already_sent()
    assert session.submit() == "confirmed" and "SendCV" not in page.evaluate("window.log")


def test_alljobs_says_what_its_form_misses(page, monkeypatch):
    session = _alljobs_session(page, monkeypatch)
    session.questions()
    assert session.submit() == "error" and session.errors == ["אופס, שכחת לענות על שאלות המעסיק"]


@pytest.mark.parametrize("state, says", [
    (dict(DIALOG="JobWithExternalLink"), "https://jobs.example.com/net-dev"), (dict(DIALOG="JobWithContacts"), "contact"),
    (dict(DIALOG="ErrorPage"), "no longer posted"), (dict(WRAP="job-button-send-vip"), "VIP"),
    (dict(AJ_SIGNED_OUT, WRAP="job-button-send-vip"), "VIP")])
def test_alljobs_says_why_a_job_can_not_be_applied_to(page, monkeypatch, state, says):
    with pytest.raises(browser.DeadEnd, match=says):
        _alljobs_session(page, monkeypatch, **state).questions()


def test_alljobs_presses_nothing_when_the_edit_form_is_not_offered(page, monkeypatch):
    session = _alljobs_session(page, monkeypatch, PENCIL="SendCV")
    with pytest.raises(browser.FillError, match="edit"):
        session.questions()
    assert page.evaluate("window.log") == []


NESS_JOB = "https://www.ness-tech.co.il/careers/job/43925"
NESS_ANSWERS = {"fullname": "Dana Levi", "email": "dana@example.com", "file-upload": "{{resume}}"}


def _ness_session(page, monkeypatch, reply=200, loads=True):
    """The runner's session on a Ness job page, whose server answers a send with `reply` (None: not at all)."""
    from backend.apply.sites import ness
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    monkeypatch.setattr(driver, "OUTCOME_WAIT", 1)
    body = (FORM.parent / "ness.html").read_text().replace("JOB_LOADS", str(loads).lower())

    def serve(route):
        if route.request.url == NESS_JOB:
            route.fulfill(content_type="text/html", body=body)
        elif route.request.url.endswith("/api/Email/send-email") and reply:
            route.fulfill(status=reply, body="{}")
        else:
            route.abort()
    page.route("**/*", serve)
    return driver.PlaywrightSession(ness.Ness(), page, NESS_JOB)


def _ness_filled(page, monkeypatch, tmp_path, reply=200):
    session = _ness_session(page, monkeypatch, reply)
    cv = tmp_path / "Dana_Levi_CV.pdf"
    cv.write_bytes(b"%PDF-1.4")
    session.fill(session.questions(), [{"qid": k, "value": v} for k, v in NESS_ANSWERS.items()], {"{{resume}}": cv})
    return session


def test_ness_needs_all_it_asks_and_knows_its_upload_is_the_resume(page, monkeypatch):
    questions = _ness_session(page, monkeypatch).questions()
    assert [(q["id"], q["name"], q["label"], q["kind"], q["required"]) for q in questions] == [
        ("fullname", "fullname", "שם מלא", "text", True), ("email", "email", "מייל", "text", True),
        ("file-upload", "resume", "העלאת קובץ קורות חיים", "file", True)]


def test_ness_sends_the_cv_for_the_job_and_sees_it_arrive(page, tmp_path, monkeypatch):
    session = _ness_filled(page, monkeypatch, tmp_path)
    assert not session.already_sent()
    assert session.submit() == "confirmed" and session.errors == []
    assert page.evaluate("window.sent") == {"subject": "הגשת מועמדות למשרה מספר 43925", "name": "Dana Levi",
                                            "email": "dana@example.com", "cv": "Dana_Levi_CV.pdf"}


@pytest.mark.parametrize("reply, says", [(413, "answered 413"), (None, "did not answer")])
def test_ness_thanking_you_for_a_cv_its_server_did_not_take_is_no_confirmation(page, tmp_path, monkeypatch, reply, says):
    session = _ness_filled(page, monkeypatch, tmp_path, reply)
    assert session.submit() == "" and page.url.endswith("/thank-you")
    assert len(session.errors) == 1 and says in session.errors[0]


def test_ness_says_when_it_takes_no_cvs(page, tmp_path, monkeypatch):
    session = _ness_filled(page, monkeypatch, tmp_path, reply=500)
    assert session.submit() == "error"
    assert len(session.errors) == 1 and "זמנית לא ניתן לשלוח קורות חיים" in session.errors[0]


def test_ness_says_what_its_form_misses(page, monkeypatch):
    session = _ness_session(page, monkeypatch)
    assert session.submit() == "error"
    assert session.errors == ["נשמח לדעת מה שמך", "יש לציין כתובת מייל תקנית", "קבצי Doc, DocX או PDF יתקבלו בברכה"]


def test_a_closed_ness_job_says_so(page):
    from backend.apply.sites import ness
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="<h1>משרות</h1>"
               if route.request.url.endswith("/careers/") else "<script>location.replace('/careers/')</script>"))
    with pytest.raises(browser.DeadEnd, match="no longer posted"):
        ness.Ness().open(page, NESS_JOB)


def test_ness_is_not_filled_before_its_job_is_there(page, monkeypatch):
    from backend.apply.sites import ness
    monkeypatch.setattr(ness, "JOB_WAIT_MS", 1000)
    with pytest.raises(browser.FillError, match="did not load"):  # its mail would not say which job the CV is for
        _ness_session(page, monkeypatch, loads=False)


# ---- sites with the form on the job's own page (backend/apply/sites/job_form.py)
ELBIT_JOB = "https://elbitsystemscareer.com/job/?jid=20414"
IBI_JOB = "https://www.ibi.co.il/career/accountant/"
SELA_JOB = "https://selacloud.com/careers/ai-tools-operation-specialist/"
BYLITH_JOB = "https://www.bylith.com/careers/position/14"
JOB_PAGES = {ELBIT_JOB: "elbit.html", IBI_JOB: "ibi.html", SELA_JOB: "sela.html", BYLITH_JOB: "bylith.html"}
JOB_ANSWERS = {
    ELBIT_JOB: {"name": "Dana Levi", "phone": "+972-50-123-4567", "email": "dana@example.com", "resume": "{{resume}}",
                "privacy": "Yes"},
    IBI_JOB: {"first_name": "Dana", "last_name": "Levi", "email": "dana@example.com", "phone": "+972-50-123-4567",
              "job_source": "לינקדאין", "cv-file": "{{resume}}", "Privacy_Policy_Approval__c": "Yes",
              "Mailing_Consent__c": "No"},
    SELA_JOB: {"form_fields[name]": "Dana", "form_fields[field_3995920]": "Levi", "form_fields[email]": "dana@example.com",
               "form_fields[field_1df47b4]": "+972-50-123-4567", "form_fields[field_8bb87ee][]": "{{resume}}"},
    BYLITH_JOB: {"full_name": "Dana Levi", "e_mail": "dana@example.com", "phone_number": "+972-50-123-4567",
                 "bylith-input-file": "{{resume}}"}}


def _job_page(page, monkeypatch, url, reply=None, listed=True, wait=1):
    """The runner's session on a job page whose server answers a send with `reply`: (status, body), None for no answer."""
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    monkeypatch.setattr(driver, "OUTCOME_WAIT", wait)
    body = (FORM.parent / JOB_PAGES[url]).read_text().replace("JOB_LISTED", str(listed).lower())

    def serve(route):
        if route.request.url == url:
            route.fulfill(content_type="text/html", body=body)
        elif route.request.method == "POST" and reply:
            route.fulfill(status=reply[0], body=json.dumps(reply[1]), content_type="application/json",
                          headers={"Access-Control-Allow-Origin": "*"})
        elif route.request.is_navigation_request():
            route.fulfill(content_type="text/html", body="<h1>תודה</h1>")
        else:
            route.abort()
    page.route("**/*", serve)
    return driver.PlaywrightSession(sites.pick_recipe(url, []), page, url)


def _job_filled(page, monkeypatch, tmp_path, url, reply=None, **kw):
    session = _job_page(page, monkeypatch, url, reply, **kw)
    cv = tmp_path / "Dana_Levi_CV.pdf"
    cv.write_bytes(b"%PDF-1.4")
    session.fill(session.questions(), [{"qid": k, "value": v} for k, v in JOB_ANSWERS[url].items()], {"{{resume}}": cv})
    return session


@pytest.mark.parametrize("url, asked", [
    # its ids are React's own and can change between two visits: each box goes by what it takes
    (ELBIT_JOB, [("name", "name", True), ("phone", "phone", True), ("email", "email", True), ("resume", "resume", True),
                 ("privacy", "privacy", True)]),
    (IBI_JOB, [("first_name", "first_name", True), ("last_name", "last_name", True), ("email", "email", True),
               ("phone", "phone", True), ("job_source", "job_source", True), ("cv-file", "resume", True),
               ("Privacy_Policy_Approval__c", "Privacy_Policy_Approval__c", True),
               ("Mailing_Consent__c", "Mailing_Consent__c", False)]),
    (SELA_JOB, [("form_fields[name]", "form_fields[name]", True),
                ("form_fields[field_3995920]", "form_fields[field_3995920]", True),
                ("form_fields[email]", "form_fields[email]", True),
                ("form_fields[field_1df47b4]", "form_fields[field_1df47b4]", True),
                ("form_fields[field_05a4150]", "form_fields[field_05a4150]", False),
                ("form_fields[field_8bb87ee][]", "resume", True)]),
    (BYLITH_JOB, [("full_name", "", True), ("e_mail", "", True), ("phone_number", "", True),
                  ("portfolio_website", "", False), ("add_anything_you_want_to_share_optional", "", False),
                  ("bylith-input-file", "resume", True)])])
def test_a_job_page_asks_only_its_own_form_and_marks_what_it_needs(page, monkeypatch, url, asked):
    questions = _job_page(page, monkeypatch, url).questions()
    assert [(q["id"], q["name"], q["required"]) for q in questions] == asked


@pytest.mark.parametrize("url, reply, sent", [
    (ELBIT_JOB, {"success": True}, {"jobId": "20414", "fullName": "Dana Levi", "phoneNumber": "+972-50-123-4567",
                                    "email": "dana@example.com", "resumeFile": "Dana_Levi_CV.pdf",
                                    "cmd": "submit-application"}),
    (IBI_JOB, {"status": "mail_sent", "message": "ההודעה נשלחה"},  # its phone box keeps 10 characters only
     {"first_name": "Dana", "last_name": "Levi", "email": "dana@example.com", "phone": "0501234567",
      "job_source": "לינקדאין", "cv-file": "Dana_Levi_CV.pdf", "Privacy_Policy_Approval__c": "true"}),
    (SELA_JOB, {"success": True, "data": {"message": "Your submission was successful."}},
     {"form_id": "e2d4173", "form_fields[name]": "Dana", "form_fields[field_3995920]": "Levi",
      "form_fields[email]": "dana@example.com", "form_fields[field_1df47b4]": "+972-50-123-4567",
      "form_fields[field_05a4150]": "", "form_fields[field_8bb87ee][]": "Dana_Levi_CV.pdf", "sfb_hp": ""}),
    (BYLITH_JOB, {}, {"cv": "Dana_Levi_CV.pdf", "name": "Dana Levi", "email": "dana@example.com", "phone": "0501234567",
                      "career_id": "14"})])
def test_a_job_page_sends_the_application_and_sees_it_arrive(page, tmp_path, monkeypatch, url, reply, sent):
    session = _job_filled(page, monkeypatch, tmp_path, url, (200, reply))
    assert not session.already_sent()
    assert session.submit() == "confirmed" and session.errors == []
    assert page.evaluate("window.sent") == sent


@pytest.mark.parametrize("url, name", [(ELBIT_JOB, "Elbit"), (IBI_JOB, "IBI"), (BYLITH_JOB, "Bylith")])
@pytest.mark.parametrize("reply, says", [((500, {}), "answered 500"), (None, "did not answer")])
def test_a_send_the_sites_server_did_not_take_is_left_for_you_to_check(page, tmp_path, monkeypatch, url, name, reply, says):
    session = _job_filled(page, monkeypatch, tmp_path, url, reply)
    assert session.submit() == ""  # not "error": it may have arrived all the same, and must not go out twice
    assert f"{name}'s server {says}: your application may not have arrived." in session.errors


def test_the_servers_answer_is_known_on_a_page_that_loads_hundreds_of_things(page, tmp_path, monkeypatch):
    """The browser keeps a page's first 250 requests: IBI's trackers make more, and its answer came after them."""
    session = _job_filled(page, monkeypatch, tmp_path, IBI_JOB, (500, {}))
    page.evaluate("Promise.all([...Array(260).keys()].map((i) => fetch('/tracker/' + i).catch(() => 0)))")
    assert session.submit() == "" and "IBI's server answered 500" in " ".join(session.errors)


def test_elbits_success_message_is_seen_though_it_goes_away(page, tmp_path, monkeypatch):
    session = _job_filled(page, monkeypatch, tmp_path, ELBIT_JOB, (200, {"success": True}), wait=20)
    started = time.monotonic()
    assert session.submit() == "confirmed" and time.monotonic() - started < 6


def test_elbit_asking_for_its_list_of_jobs_is_no_send(page, monkeypatch):
    """Without its jobs.json the page asks the same address for the jobs that it sends applications to."""
    session = _job_page(page, monkeypatch, ELBIT_JOB, (200, []))
    page.evaluate("fetch('https://niloo-server.herokuapp.com/actions-elbit', {method: 'POST', body: '{}'})")
    page.wait_for_timeout(300)
    assert not session.already_sent()


def test_ibi_sees_its_thank_you_page(page, tmp_path, monkeypatch):
    session = _job_filled(page, monkeypatch, tmp_path, IBI_JOB,
                          (200, {"status": "mail_sent", "message": "", "redirect": "/תודה/"}))
    assert session.submit() == "confirmed"
    page.wait_for_url("**/%D7%AA%D7%95%D7%93%D7%94/")
    assert session.outcome() == "confirmed"


@pytest.mark.parametrize("status", ["mail_failed", "spam"])
def test_ibi_says_why_its_form_was_not_sent(page, tmp_path, monkeypatch, status):
    session = _job_filled(page, monkeypatch, tmp_path, IBI_JOB, (200, {"status": status, "message": "ההודעה לא נשלחה"}))
    assert session.submit() == "error" and session.errors == ["ההודעה לא נשלחה"]


def test_bylith_says_what_its_form_misses(page, monkeypatch):
    session = _job_page(page, monkeypatch, BYLITH_JOB)
    assert session.submit() == "error"
    assert session.errors == ["Full name field is required.", "E-Mail field is required.",
                              "Phone number field is required.", "CV field is required."]


@pytest.mark.parametrize("url", [IBI_JOB, SELA_JOB, BYLITH_JOB])
def test_a_job_page_that_is_gone_says_the_job_is_closed(page, url):
    page.route("**/*", lambda route: route.fulfill(status=404, content_type="text/html", body="<h1>Page not found</h1>"))
    with pytest.raises(browser.DeadEnd, match="no longer posted"):
        sites.pick_recipe(url, []).open(page, url)


def test_an_elbit_job_that_is_not_listed_says_it_is_closed(page, monkeypatch):
    with pytest.raises(browser.DeadEnd, match="no longer posted"):
        _job_page(page, monkeypatch, ELBIT_JOB, listed=False)


def test_a_job_page_whose_form_never_shows_is_no_closed_job(page, monkeypatch):
    from backend.apply.sites import job_form
    monkeypatch.setattr(job_form, "FORM_WAIT_MS", 500)
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="<h1>Bylith</h1>"))
    with pytest.raises(browser.FillError, match="did not load") as failed:
        sites.pick_recipe(BYLITH_JOB, []).open(page, BYLITH_JOB)
    assert not isinstance(failed.value, browser.DeadEnd)


def test_ashby_reads_each_field_entry(page):
    from backend.apply.sites import ashby
    page.route("**/*", lambda route: route.abort())
    page.set_content((FORM.parent / "ashby.html").read_text())
    recipe = ashby.Ashby()
    questions = recipe.questions(page.main_frame, "https://jobs.ashbyhq.com/semperis/5ca21118/application")
    assert [(q["name"][:12], q["label"][:30], q["kind"], q["required"]) for q in questions] == [
        ("_systemfield", "Legal First and Last Name", "text", True),
        ("f21e8226-bf2", "Preferred Name", "text", False),
        ("_systemfield", "Email", "text", True),
        ("d26a5b62-03d", "Phone", "text", True),
        ("_systemfield", "City/ State/ Country", "choice", True),
        ("_systemfield", "Resume", "file", True),
        ("c52d151d-e41", "Positions near an office or wi", "yes_no", True),
        ("e2b7fb34-c31", "Have you ever worked for Sempe", "yes_no", True),
        ("2b62976e-7cd", "How did you hear about us?", "choice", True),
        ("abdef810-941", "Do you have the legal right to", "yes_no", True),
        ("0b666df6-f4d", "Do you now or will you in the ", "yes_no", True),
        ("5f42c5a7-2b0", "What is your primary language?", "text", True),
        ("99217d8b-e03", "Do you speak, write, or unders", "yes_no", True),
        ("81427fd6-13d", "What is your available start d", "text", False),
        ("c8ece06e-426", "What is your desired salary?", "text", False),
    ]
    by_label = {q["label"][:10]: q for q in questions}
    assert by_label["City/ Stat"]["name"] == "_systemfield_location"
    # the radios' name changes on every page load; the field's path doesn't, so answers approved earlier still match
    assert [q["id"] for q in questions if q["kind"] == "choice"] == ["_systemfield_location",
                                                                     "2b62976e-7cd9-471a-ab95-6763083d8de3"]
    assert by_label["Have you e"]["options"] == ["Yes", "No"]
    assert page.locator(by_label["Have you e"]["locator"]).get_by_role("button").count() == 2
    assert recipe.submit_button(page.main_frame).count() == 1

    page.set_content('<div data-field-path="_systemfield_name"><label class="ashby-application-form-question-title" '
                     'for=n>First Name</label><input id=n name=_systemfield_name></div>')
    assert [q["name"] for q in recipe.questions(page.main_frame, "")] == ["first_name"]  # a full-name field relabelled

    page.set_content('<div data-field-path="9ed8d3f8"><label class="_required_f7 ashby-application-form-question-title" '
                     'for=x>Security Clearance Status</label>' + "".join(
                         f'<input type=checkbox id=r{i}_9ed8d3f8 name="{o}"><label for=r{i}_9ed8d3f8>{o}</label>'
                         for i, o in enumerate(["None", "Secret", "Top Secret"])) + '</div>')
    group = recipe.questions(page.main_frame, "")
    assert [(q["id"], q["label"], q["kind"], q["required"], q["options"], q["locator"]) for q in group] == [
        ("9ed8d3f8", "Security Clearance Status", "multi_choice", True, ["None", "Secret", "Top Secret"],
         '[data-field-path="9ed8d3f8"]')]


def test_lever_reads_its_question_blocks(page):
    from backend.apply.sites import lever
    page.route("**/*", lambda route: route.abort())
    page.set_content((FORM.parent / "lever.html").read_text())
    recipe = lever.Lever()
    questions = recipe.questions(page.main_frame, "https://jobs.lever.co/cloudinary/0d67911a/apply")
    assert [(q["id"], q["label"][:40], q["kind"], q["required"]) for q in questions] == [
        ("resume", "Resume/CV", "file", False),
        ("name", "Full name", "text", True),
        ("pronouns", "Pronouns", "multi_choice", False),
        ("email", "Email", "text", True),
        ("phone", "Phone", "text", False),
        ("location", "Current location", "text", True),
        ("org", "Current company", "text", False),
        ("urls[LinkedIn]", "LinkedIn URL", "text", True),
        ("urls[GitHub]", "GitHub URL", "text", False),
        ("urls[Portfolio]", "Portfolio URL", "text", False),
        ("urls[Twitter]", "Twitter URL", "text", False),
        ("urls[Other]", "Other website", "text", False),
        ("consent[marketing]", "Yes, Cloudinary can contact me about fut", "checkbox", False),
    ]
    assert questions[2]["options"][:3] == ["He/him", "She/her", "They/them"]
    assert recipe.submit_button(page.main_frame).count() == 1


def test_lever_picks_the_location_from_its_suggestions(page, monkeypatch):
    from backend.apply.sites import lever
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    page.set_content(
        '<li class=application-question><div class=application-label>Current location</div>'
        '<input id=location-input name=location><input type=hidden name=selectedLocation>'
        '<div class=dropdown-results></div></li><script>'
        'document.getElementById("location-input").addEventListener("input", (e) => {'
        ' const box = document.querySelector(".dropdown-results");'
        ' box.innerHTML = e.target.value.length < 3 ? "" : ["Netanya, ISR", "Netanya Beach, ISR"].map('
        '  (t, i) => `<div class=dropdown-location id=location-${i}>${t}</div>`).join("");'
        ' box.querySelectorAll(".dropdown-location").forEach((o) => o.onclick = () => {'
        '  document.querySelector("[name=selectedLocation]").value = JSON.stringify({name: o.textContent});'
        '  e.target.value = o.textContent; box.innerHTML = ""; }); });</script>')
    recipe = lever.Lever()
    question = recipe.questions(page.main_frame, "")[0]
    recipe.fill(page.main_frame, [question], [{"qid": question["id"], "value": "Netanya", "source": "profile"}], {})
    assert page.input_value("[name=selectedLocation]") == '{"name":"Netanya, ISR"}'


def test_lever_thanks_page_is_a_confirmation(page):
    from backend.apply.sites import lever
    page.route("https://jobs.lever.co/**", lambda route: route.fulfill(content_type="text/html", body="<p>Done</p>"))
    page.goto("https://jobs.lever.co/cloudinary/0d67911a/thanks")
    assert lever.Lever().outcome(page) == "confirmed"


def test_lever_fills_after_it_has_read_the_resume(page, monkeypatch, tmp_path):
    from backend.apply.sites import lever
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)
    resume = tmp_path / "Dana_Levi_CV.pdf"
    resume.write_bytes(b"%PDF")
    page.set_content(  # like Lever: reading the uploaded resume fills the company a moment later
        '<li class=application-question><div class=application-label>Resume/CV</div><input type=file id=resume '
        'name=resume><span class=resume-upload-success hidden>Success!</span></li>'
        '<li class=application-question><div class=application-label>Current company</div><input name=org></li>'
        '<script>resume.onchange = () => setTimeout(() => { document.querySelector("[name=org]").value = "Parsed Co";'
        ' document.querySelector(".resume-upload-success").hidden = false; }, 300);</script>')
    recipe = lever.Lever()
    questions = recipe.questions(page.main_frame, "")
    recipe.fill(page.main_frame, questions, [{"qid": "resume", "value": "{{resume}}", "source": "file"},
                                             {"qid": "org", "value": "Acme", "source": "bank"}],
                {"{{resume}}": resume})
    page.wait_for_timeout(500)  # past the page's own fill
    assert page.input_value("[name=org]") == "Acme"


# ---------------------------------------------------------------- captchas and the app's Chrome (humanbrowser)
def test_detect_challenge_sees_an_unticked_captcha_box(page):
    anchor = "https://www.google.com/recaptcha/api2/anchor?k=test&size=normal"
    page.route("**/recaptcha/api2/anchor**", lambda r: r.fulfill(content_type="text/html", body=(
        '<span id=recaptcha-anchor role=checkbox aria-checked=false style="display:block;width:28px;height:28px">'
        "</span>")))
    page.set_content(f'<iframe src="{anchor}" style="width:304px;height:78px;border:0"></iframe>')
    page.wait_for_load_state("load")
    assert browser.detect_challenge(page) == "captcha"


def test_solve_captcha_says_what_cleared_it(monkeypatch):
    monkeypatch.setattr(driver.captchas, "clear", lambda page, models: [Result("recaptcha", "puzzle", ("Nemotron",))])
    monkeypatch.setattr(driver.vision, "from_env", lambda gemini_models: [])
    assert driver.solve_captcha(None) == "Solved the picture puzzle with Nemotron."
    monkeypatch.setattr(driver.captchas, "clear", lambda page, models: None)
    assert driver.solve_captcha(None) == ""


@pytest.fixture
def site(tmp_path):
    """A local page (127.0.0.1 counts as a secure origin, as a real site would be)."""
    (tmp_path / "index.html").write_text("<p>hello</p>")
    handler = lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=str(tmp_path))  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def test_a_chrome_you_closed_is_started_again(tmp_path, monkeypatch, site):
    try:
        chrome.find()
    except StartFailed as e:
        pytest.skip(f"No Chrome or Chromium on this machine: {e}")
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "profile"))
    shared = browser.Browser()

    def run():  # in a thread of its own, as in the worker (this module's Playwright holds the main thread)
        try:
            shared.page(headed=False)
            first = shared._session.chrome.process
            first.terminate()  # as closing its window would
            first.wait(10)
            page = shared.page(headed=False)
            page.goto(site)
            return shared._session.chrome.process is not first and page.inner_text("p") == "hello"
        finally:
            shared.close()

    with ThreadPoolExecutor(1) as thread:
        assert thread.submit(run).result(timeout=120)


# ---------------------------------------------------------------- LinkedIn
LI_JOB = "https://www.linkedin.com/jobs/view/4503127074/"
LI_PAGE = (FORM.parent / "linkedin.html").read_text()
LI_BUTTON = '<button type="button" aria-label="Easy Apply to this job" id="easy"><span>Easy Apply</span></button>'


@pytest.fixture
def linkedin(page, monkeypatch):
    """LinkedIn's recipe with its long pauses cut short (its mouse, keys and wheel stay as they are)."""
    from backend.apply.sites import linkedin
    for name in ("READ_MS", "LOOK_MS", "FIELD_MS", "DONE_MS"):
        monkeypatch.setattr(linkedin, name, (200, 400))

    def serve(body=LI_PAGE):
        page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=body)
                   if route.request.url.startswith("https://www.linkedin.com/") else route.abort())
        recipe = linkedin.LinkedIn()
        return recipe, recipe.open(page, recipe.form_url(LI_JOB))
    return serve


def _pick(asked, **values):
    """Answers by a word in the question's label."""
    return [{"qid": next(q["id"] for q in asked if word in q["label"]), "value": v} for word, v in values.items()]


def _seen(page, *types):
    return [e for e in page.evaluate("window.seen") if e["type"] in types]


def test_linkedin_walks_easy_apply_to_submit_as_a_person_would(page, linkedin, tmp_path):
    recipe, frame = linkedin()
    asked = recipe.questions(frame, LI_JOB)
    assert [(q["label"], q["kind"], q["required"]) for q in asked] == [
        ("Email address", "choice", False), ("Phone country code", "choice", False),  # LinkedIn filled these in
        ("Mobile phone number", "text", True), ("City", "text", False)]
    assert asked[0]["options"] == ["dana@example.com", "old@example.com"]
    keys = {q["locator"].removeprefix("#"): q["id"] for q in asked}
    before = len(_seen(page, "change"))
    recipe.fill(frame, asked, _pick(asked, Email="dana@example.com", Mobile="+972-52-123-4567", City="Tel Aviv"), {})
    assert [keys[e["on"]] for e in _seen(page, "change")[before:]] == ["mobile_phone_number", "city"]  # the rest was right
    assert recipe.next_page(frame)

    asked = recipe.questions(frame, LI_JOB)
    assert [(q["id"], q["kind"], q["required"]) for q in asked] == [("resume", "file", True)]
    with pytest.raises(browser.FillError, match="No file for “Resume”"):
        recipe.fill(frame, asked, [{"qid": "resume", "value": "my cv"}], {})
    cv = tmp_path / "Dana_Levi_CV.pdf"
    cv.write_bytes(b"%PDF-1.4")
    recipe.fill(frame, asked, [{"qid": "resume", "value": "{{resume}}"}], {"{{resume}}": cv})
    assert recipe.next_page(frame)

    asked = recipe.questions(frame, LI_JOB)
    assert [(q["label"], q["kind"], q["options"]) for q in asked] == [
        ("How many years of work experience do you have with Python?", "text", []),
        ("Are you legally authorized to work in Israel?", "choice", ["Yes", "No"]),
        ("What is your level of English?", "choice", ["Basic", "Conversational", "Professional", "Native", "11"]),
        ("Why do you want this job?", "long_text", [])]
    why = "I built agents that plan, call tools and check their own work, twice."
    recipe.fill(frame, asked, _pick(asked, Python="2", authorized="Yes", English="Professional", Why=why), {})
    assert recipe.next_page(frame)

    assert recipe.questions(frame, LI_JOB) == [] and page.evaluate("window.sent") is None
    recipe.fill(frame, [], [], {})
    assert not recipe.next_page(frame) and recipe.outcome(page) == ""
    recipe.submit(frame)
    page.wait_for_function("window.sent")
    assert recipe.outcome(page) == "confirmed"
    assert page.evaluate("window.sent") == {
        "email": "dana@example.com", "country": "il", "phone": "521234567", "city": "Tel Aviv-Yafo, Tel Aviv District, Israel",
        "resume": {"name": cv.name, "sent": "now"}, "years": "2", "allowed": "Yes", "english": "Professional", "why": why, "follow": False}
    _as_a_person_would(page)


def _as_a_person_would(page) -> None:
    """What the page itself could tell about whoever used it."""
    seen = page.evaluate("window.seen")
    assert [e for e in seen if not e["trusted"]] == [] and page.evaluate("window.marks") == []
    where, moves = (None, None), 0
    for e in seen:  # every press is where the mouse travelled to
        if e["type"] == "mousemove":
            where, moves = (e["x"], e["y"]), moves + 1
        elif e["type"] == "mousedown":
            assert moves >= 5 and abs(e["x"] - where[0]) < 2 and abs(e["y"] - where[1]) < 2, e
            moves = 0
    keys = [e["at"] for e in seen if e["type"] == "keydown" and len(e["key"]) == 1]
    gaps = [b - a for a, b in zip(keys, keys[1:]) if b - a < 1000]
    assert len(keys) > 80 and statistics.pstdev(gaps) > 30 and min(gaps) > 40  # a key at a time, unevenly
    assert len([e for e in seen if e["type"] == "wheel"]) > 5


def test_linkedin_says_what_the_form_refuses(page, linkedin):
    recipe, frame = linkedin()
    recipe.questions(frame, LI_JOB)
    with pytest.raises(browser.FillError, match="next step: Mobile phone number"):
        recipe.next_page(frame)  # it is missing


def test_linkedin_knows_a_question_again_when_its_page_makes_up_new_ids(page, linkedin):
    recipe, frame = linkedin()
    first = recipe.questions(frame, LI_JOB)
    page.unroute("**/*")
    recipe, frame = linkedin()
    again = recipe.questions(frame, LI_JOB)
    assert [q["locator"] for q in first] != [q["locator"] for q in again]
    assert [q["id"] for q in first] == [q["id"] for q in again] == [
        "email_address", "phone_country_code", "mobile_phone_number", "city"]


def _linkedin_resume_step(linkedin, body, cv):
    """The resume step, with an earlier CV picked and another of the new one's name; and the answer to it."""
    cv.write_bytes(b"%PDF-1.4")
    recipe, frame = linkedin(body.replace('phone number*", "tel"', 'phone number*", "tel", "521234567"'))
    recipe.questions(frame, LI_JOB)
    assert recipe.next_page(frame)
    asked = recipe.questions(frame, LI_JOB)
    assert [(q["id"], q["label"], q["kind"], q["required"]) for q in asked] == [("resume", "Resume", "file", True)]
    return lambda: recipe.fill(frame, asked, [{"qid": "resume", "value": "{{resume}}"}], {"{{resume}}": cv})


@pytest.mark.parametrize("change", [
    ("resumes.unshift(", "void ("),                     # it takes nothing, and says nothing
    ("resumes.unshift(", "resumes.push("),              # it takes the file, and leaves another picked
    ("resumes.unshift(", "resumes.push(resumes.shift()); void ("),  # it takes nothing, and picks the old one of that name
])
def test_linkedin_never_goes_on_with_a_resume_you_sent_before(page, linkedin, tmp_path, monkeypatch, change):
    monkeypatch.setattr("backend.apply.sites.linkedin.UPLOAD_WAIT_MS", 1500)
    fill = _linkedin_resume_step(linkedin, LI_PAGE.replace(*change), tmp_path / "Dana_Levi_CV.pdf")
    with pytest.raises(browser.FillError, match="did not take the CV"):
        fill()


def test_linkedin_asks_for_a_resume_when_none_was_sent_before(page, linkedin, tmp_path):
    _linkedin_resume_step(linkedin, LI_PAGE.replace("const cards = ", "resumes.length = 0;\nconst cards = "), tmp_path / "cv.pdf")()
    assert page.locator("#cards input:checked").get_attribute("aria-label") == "cv.pdf"


def test_linkedin_says_when_there_is_nowhere_to_upload(page, linkedin, tmp_path, monkeypatch):
    monkeypatch.setattr("backend.apply.sites.linkedin.PICKER_WAIT_MS", 4000)
    fill = _linkedin_resume_step(linkedin, LI_PAGE.replace("  box.click();\n", ""), tmp_path / "cv.pdf")
    with pytest.raises(browser.FillError, match="did not take the CV"):
        fill()


def test_linkedin_tells_two_questions_of_the_same_words_apart(page, linkedin):
    recipe, frame = linkedin(LI_PAGE.replace('"City*"', '"Mobile phone number*"'))
    assert [q["id"] for q in recipe.questions(frame, LI_JOB)][2:] == ["mobile_phone_number", "mobile_phone_number#2"]


def test_linkedin_picks_a_country_by_its_words(page, linkedin):
    recipe, frame = linkedin()
    asked = recipe.questions(frame, LI_JOB)
    recipe.fill(frame, asked, _pick(asked, country="Germany (+49)", Mobile="+49 151 23456789"), {})
    assert page.locator("select").nth(1).input_value() == "de"
    assert page.locator("[type=tel]").input_value() == "15123456789"


@pytest.mark.parametrize("card, error, says", [
    ("<p>Application submitted</p><p>1 day ago</p>", "AlreadySent", "already applied"),
    ("<p>No longer accepting applications</p>", "DeadEnd", "no longer accepts"),
    ('<a href="https://acme.example/jobs/1" aria-label="Apply on company website">Apply</a>', "DeadEnd",
     "Application form link"),
])
def test_linkedin_stops_where_easy_apply_cannot_work(page, linkedin, card, error, says):
    recipe, frame = linkedin(LI_PAGE.replace(LI_BUTTON, card).replace(
        'document.getElementById("easy").addEventListener', 'document.addEventListener'))
    with pytest.raises(getattr(browser, error), match=says):
        recipe.questions(frame, LI_JOB)


def test_linkedin_words_hidden_in_the_page_say_nothing_about_you(page, linkedin):
    recipe, frame = linkedin(LI_PAGE.replace("<main>", "<main><p hidden>Application submitted</p>"))
    assert recipe.questions(frame, LI_JOB)


@pytest.mark.parametrize("path", ["/checkpoint/challenge/AgE", "/login?session_redirect=x", "/authwall?trk=x"])
def test_linkedins_checks_and_sign_in_are_for_you(page, linkedin, path):
    recipe, _ = linkedin()
    assert recipe.challenge(page) == ""
    page.goto("https://www.linkedin.com" + path)
    assert recipe.challenge(page) == "login"


def test_linkedin_signed_out_asks_you_to_sign_in(page, linkedin):
    recipe, _ = linkedin('<a data-tracking-control-name="public_jobs_nav-header-signin" href="/login">Sign in</a>')
    assert recipe.challenge(page) == "login"


def test_linkedin_never_presses_through_what_covers_a_button(page, linkedin):
    recipe, frame = linkedin(LI_PAGE.replace("</main>", '</main><div style="position:fixed;inset:0;z-index:9"></div>'))
    with pytest.raises(browser.FillError, match="could not be reached"):
        recipe.questions(frame, LI_JOB)
    assert _seen(page, "click") == []


def test_killing_chrome_frees_a_page_that_never_answers(tmp_path, monkeypatch, chromium):
    """In a thread of its own, as in the worker (this one has the tests' Playwright). The runner then takes a picture
    and closes the session on the dead page, and the next page starts Chrome again."""
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))

    def work():
        shared = browser.Browser()
        try:
            recipe = sites.pick_recipe(FORM.as_uri(), [])
            session = driver.PlaywrightSession(recipe, shared.page(headed=False), FORM.as_uri())
            timer = threading.Timer(1, shared.kill)
            timer.start()
            began = time.monotonic()
            with pytest.raises(PlaywrightError):
                session.page.evaluate("() => new Promise(() => {})")
            assert time.monotonic() - began < 10
            assert runner._picture(session) is None
            with pytest.raises(PlaywrightError):  # "no" would let what may have been sent be sent again
                session.already_sent()
            session.close()
            assert shared.page(headed=False).evaluate("1 + 1") == 2
        finally:
            shared.close()

    with ThreadPoolExecutor(1) as pool:
        pool.submit(work).result(60)


def never_answers(shared):
    """A call to the page that never returns, given up on after a second as worker.end_a_hung_step does. The second is
    counted from the call, so it is always this step that ends, however long Chrome took to start."""
    def give_up():
        timing.doing(43).give_up()
        shared.kill()

    def ask(page, *args, **kwargs):
        timer = threading.Timer(1, give_up)
        timer.start()
        try:
            page.evaluate("() => new Promise(() => {})")
        finally:
            timer.cancel()
    return ask


def opening_hangs(shared, says):
    """Open the form as the worker does, in a thread of its own: it ends as Hung, with this message."""
    def work():
        try:
            with timing.run(43), pytest.raises(timing.Hung, match=says):
                driver.PlaywrightDriver(shared).open("generic", FORM.as_uri(), headed=False)
        finally:
            shared.close()

    with ThreadPoolExecutor(1) as pool:
        pool.submit(work).result(60)


def test_a_page_that_never_loads_ends_as_hung(tmp_path, monkeypatch, chromium):
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    shared, stuck = browser.Browser(), Recipe()
    monkeypatch.setattr(stuck, "open", never_answers(shared))
    monkeypatch.setattr(driver.fixes, "repaired", lambda recipe, fix, url: stuck)
    opening_hangs(shared, r"stopped answering \(load page\)")


def test_killing_a_browser_that_is_not_running_does_nothing():
    browser.Browser().kill()


@pytest.mark.parametrize("fails", [False, True])
def test_chrome_can_be_killed_from_the_moment_it_is_up(tmp_path, monkeypatch, fails):
    """The download setting is the first thing asked of it, and nothing else limits how long that may take."""
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    shared, reachable = browser.Browser(), []

    class Asked(NoChrome):
        def send(self, *args):
            reachable.append(shared._session is self)
            if fails:
                raise PlaywrightError("Target closed")

        def close(self):
            pass
    monkeypatch.setattr(browser.humanbrowser, "launch", lambda profile, **kw: Asked())
    shared._playwright = NoChrome()
    if fails:
        with pytest.raises(PlaywrightError):
            shared.page(headed=False)
    else:
        shared.page(headed=False)
    assert reachable == [True] and (shared._session is None) == fails


class Fails(Recipe):
    """A form that can't be opened."""
    key = "fails"

    def open(self, page, url):
        raise browser.FillError("No form here.")


def test_a_hang_while_a_form_that_did_not_open_is_looked_at_is_a_hang_that_says_why(tmp_path, monkeypatch, chromium):
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "browser"))
    shared = browser.Browser()
    monkeypatch.setattr(driver.fixes, "repaired", lambda recipe, fix, url: Fails())
    monkeypatch.setattr(driver.evidence, "capture", never_answers(shared))
    opening_hangs(shared, r"stopped answering \(picture\)\. No form here")
