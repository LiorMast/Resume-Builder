"""Repairs on a real page: steps added to a recipe, a rewritten recipe, and the guards (skipped without Chromium)."""
import pytest

pytest.importorskip("playwright.sync_api")

from backend.apply import browser, driver, fixes, sites  # noqa: E402
from backend.apply.browser import DeadEnd, FillError, NotSent  # noqa: E402
from backend.apply.evidence import OpenFailed  # noqa: E402
from tests.test_apply_browser import FORM, chromium, page, playwright  # noqa: E402, F401
from tests.test_apply_evidence import oddco  # noqa: E402, F401
from tests.test_apply_fixes import GOOD, reply, step  # noqa: E402

pytestmark = pytest.mark.browser
GO = {"action": "click", "frames": [], "target": [{"by": "css", "value": "#go"}], "value": ""}
ANSWERS = [{"qid": "first_name", "value": "Dana"}, {"qid": "email", "value": "dana@example.com"}]


@pytest.fixture(autouse=True)
def no_pauses(monkeypatch):
    monkeypatch.setattr(browser.random, "uniform", lambda a, b: 0)


def css(selector, action="click", value="", **part):
    return {"action": action, "frames": [], "target": [{"by": "css", "value": selector, **part}], "value": value}


def session(page, url, *, fix=None, **parts):  # noqa: F811
    fix = fix or fixes.build("steps", reply(**parts), url=url)
    return driver.PlaywrightSession(fixes.repaired(sites.GENERIC, fix, url), page, url)


def test_the_generic_recipe_cannot_send_the_odd_form(page, oddco):  # noqa: F811
    s = driver.PlaywrightSession(sites.GENERIC, page, oddco["url"])
    with pytest.raises(NotSent):
        s.submit()


def test_submit_steps_send_a_form_whose_button_the_recipe_missed(page, oddco):  # noqa: F811
    s = session(page, oddco["url"], submit=[GO])
    questions = s.questions()
    s.fill(questions, ANSWERS, {})
    assert not s.already_sent()
    assert s.submit() == "confirmed" and "first_name=Dana" in oddco["posts"][0]


def test_field_steps_pick_an_option_inside_a_tree(page, oddco):  # noqa: F811
    """Application #33's problem: the option is in a branch that has to be opened first."""
    pick = [css("#src"), css(".branch", has_text="Websites"),
            {"action": "click", "frames": [], "target": [{"by": "text", "value": "{{value}}", "exact": True}], "value": ""}]
    s = session(page, oddco["url"], submit=[GO], fields=[{"qid": "how_did_you_hear_about_us", "selector": "", "steps": pick}])
    questions = s.questions()
    source = next(q for q in questions if q["label"].startswith("How did you hear"))
    s.recipe.fix["fields"][0]["qid"] = source["id"]
    s.fill(questions, [*ANSWERS, {"qid": source["id"], "value": "Corporate website"}], {})
    held = {v["label"]: v["value"] for v in s.values()}
    assert held["How did you hear about us?"] == "Corporate website" and held["First name *"] == "Dana"


def test_a_corrected_selector_is_used_for_its_question(page):  # noqa: F811
    page.route("**/*", lambda r: r.fulfill(content_type="text/html", body='<form><label for=a>Name</label><input id=a>'
                                           '<label for=b>Nick</label><input id=b></form>'))
    s = session(page, "https://x.example/job", fields=[{"qid": "a", "selector": "#b", "steps": []}])
    s.fill([{**q, "id": "a"} for q in s.questions()[:1]], [{"qid": "a", "value": "Dana"}], {})
    assert page.input_value("#b") == "Dana" and page.input_value("#a") == ""


@pytest.mark.parametrize("parts", [
    {"after_fill": [{"form_page": 1, "steps": [css("button[type=submit]")]}]},
    {"fields": [{"qid": "email", "selector": "", "steps": [css("#email", "press", "Enter")]}]},
    {"next": [{"form_page": 1, "steps": [css("button[type=submit]")]}]},
])
def test_steps_elsewhere_never_send_the_form(page, parts):  # noqa: F811
    url = (FORM.parent / "generic_apply.html").as_uri()
    s = session(page, url, **parts)
    with pytest.raises(FillError, match="would have sent"):
        s.fill(s.questions(), ANSWERS, {})
        s.next_page()
    assert "Thank you" not in page.inner_text("body")


def test_a_submit_step_that_finds_nothing_sent_nothing(page, oddco, monkeypatch):  # noqa: F811
    monkeypatch.setattr(fixes, "FIND_MS", 500)
    s = session(page, oddco["url"], submit=[css("#no-such-button")])
    with pytest.raises(NotSent):
        s.submit()


def test_a_submit_step_lost_after_a_click_may_have_sent_it(page, oddco, monkeypatch):  # noqa: F811
    monkeypatch.setattr(fixes, "FIND_MS", 500)
    s = session(page, oddco["url"], submit=[GO, css("#confirm")])
    with pytest.raises(FillError) as e:
        s.submit()
    assert not isinstance(e.value, NotSent)


def test_opening_steps_go_on_from_where_the_recipe_got_stuck(page, oddco):  # noqa: F811
    class Stuck(sites.GENERIC.__class__):
        key = "stuck"

        def open(self, page, url):  # noqa: F811
            page.goto(url)
            raise FillError("The dialog did not open.")
    fix = fixes.build("steps", reply(after_open=[css("#first_name", "wait")]), url=oddco["url"])
    s = driver.PlaywrightSession(fixes.repaired(Stuck(), fix, oddco["url"]), page, oddco["url"])
    assert [q["id"] for q in s.questions()][:2] == ["first_name", "email"]


def test_a_rewritten_recipe_sends_the_form(page, oddco, tmp_path):  # noqa: F811
    path = tmp_path / "recipe.py"
    path.write_text(GOOD.replace('        frame.locator("#cv").set_input_files(str(files["{{resume}}"]))\n', ""))
    s = session(page, oddco["url"], fix={"kind": "code", "path": str(path), "answers": []})
    s.fill(s.questions(), ANSWERS, {})
    assert s.submit() == "confirmed" and "first_name=Dana" in oddco["posts"][0]


class OneTab:
    """The app's browser, handing out the test's own tab."""

    def __init__(self, tab):
        self.tab = tab

    def page(self, *, headed):
        return self.tab


def test_a_form_that_does_not_open_leaves_its_evidence(chromium, oddco, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sites, "load", lambda: {"recorded": [], "trusted": {}})
    tab = chromium.new_page()
    with pytest.raises(OpenFailed, match="send-CV dialog did not open") as e:
        monkeypatch.setattr("backend.apply.sites.gotfriends.DIALOG_WAIT_MS", 500)
        driver.PlaywrightDriver(OneTab(tab)).open("gotfriends", oddco["url"], headed=False)
    assert e.value.evidence.title == "Join Oddco" and e.value.evidence.form_shot and tab.is_closed()


def test_a_careful_page_that_does_not_open_is_not_marked_or_resized(chromium, oddco, monkeypatch):  # noqa: F811
    class Stuck(sites.GENERIC.__class__):
        careful = True

        def open(self, page, url):  # noqa: F811
            page.goto(url)
            page.evaluate("""() => { window.touched = []; addEventListener("resize", () => touched.push("resize"));
              new MutationObserver((all) => all.forEach((m) => touched.push(m.attributeName || m.addedNodes[0]?.nodeName)))
                .observe(document, {subtree: true, childList: true, attributes: true}); }""")
            raise FillError("The dialog did not open.")
    monkeypatch.setattr(sites, "load", lambda: {"recorded": [], "trusted": {}})
    monkeypatch.setattr(sites, "GENERIC", Stuck())
    tab, touched = chromium.new_page(), []
    monkeypatch.setattr(tab, "close", lambda: touched.extend(tab.evaluate("window.touched")))
    with pytest.raises(OpenFailed) as e:
        driver.PlaywrightDriver(OneTab(tab)).open("generic", oddco["url"], headed=False)
    assert touched == [] and e.value.evidence.form_shot


def test_a_page_where_nothing_can_work_closes_and_says_why_as_it_is(chromium, oddco, monkeypatch):  # noqa: F811
    class Closed(sites.GENERIC.__class__):
        def open(self, page, url):  # noqa: F811
            raise DeadEnd("This job is no longer posted.")
    monkeypatch.setattr(sites, "load", lambda: {"recorded": [], "trusted": {}})
    monkeypatch.setattr(sites, "GENERIC", Closed())
    tab = chromium.new_page()
    with pytest.raises(DeadEnd, match="no longer posted"):
        driver.PlaywrightDriver(OneTab(tab)).open("generic", oddco["url"], headed=False)
    assert tab.is_closed()


def test_a_session_says_early_that_the_form_was_sent(page, oddco):  # noqa: F811
    s = session(page, oddco["url"], submit=[GO])
    page.click("#go")  # as a rewritten recipe's fill() might
    page.wait_for_selector("text=Thank you")
    assert s.already_sent() and s.evidence().title == "Join Oddco"
