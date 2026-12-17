"""Pointer and keys at a person's pace, on real Chromium (skipped without it)."""
import pytest

pytest.importorskip("playwright.sync_api")

from backend.apply import human  # noqa: E402

pytestmark = pytest.mark.browser
PAGE = """<body style="margin:0;height:3000px">
<button id=go style="position:absolute;left:300px;top:200px;width:120px;height:40px">Go</button>
<input id=name style="position:absolute;left:50px;top:400px">
<button id=far style="position:absolute;left:100px;top:2400px">Far down</button>
<script>
window.moves = 0; window.clicks = [];
addEventListener("mousemove", () => window.moves++);
addEventListener("click", (e) => {
  const r = e.target.getBoundingClientRect();
  window.clicks.push({id: e.target.id, trusted: e.isTrusted,
                      inside: e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom});
});
</script></body>"""


@pytest.fixture(scope="module")
def chromium():
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        instance = pw.chromium.launch(headless=True)
    except Exception as e:  # Chromium not downloaded on this machine
        pw.stop()
        pytest.skip(f"Chromium is not available: {e}")
    yield instance
    instance.close()
    pw.stop()


@pytest.fixture
def page(chromium):
    page = chromium.new_page()
    page.set_content(PAGE)
    yield page
    page.close()


def test_a_click_travels_there_and_lands_inside(page):
    human.click(page.locator("#go"))
    assert page.evaluate("window.moves") >= 5
    assert page.evaluate("window.clicks") == [{"id": "go", "trusted": True, "inside": True}]


def test_the_next_click_starts_where_the_last_ended(page):
    human.click(page.locator("#go"))
    human.click(page.locator("#name"))
    assert [c["id"] for c in page.evaluate("window.clicks")] == ["go", "name"]


def test_an_element_out_of_view_is_scrolled_to(page):
    human.click(page.locator("#far"))
    assert page.evaluate("window.clicks") == [{"id": "far", "trusted": True, "inside": True}]
    assert page.evaluate("scrollY") > 0


def test_typing_gives_the_exact_text(page):
    box = page.locator("#name")
    human.click(box)
    human.type_keys(box, "Dana Levi, QA")
    assert box.input_value() == "Dana Levi, QA"


def test_a_drag_presses_carries_and_releases(page):
    page.evaluate("""() => {
      window.drag = [];
      addEventListener("mousedown", (e) => drag.push(["down", e.clientX, e.clientY]));
      addEventListener("mousemove", (e) => { if (e.buttons) drag.push(["held", e.clientX, e.clientY]); });
      addEventListener("mouseup", (e) => drag.push(["up", e.clientX, e.clientY]));
    }""")
    human.drag(page, 100, 100, 400, 300)
    drag = page.evaluate("window.drag")
    assert drag[0] == ["down", 100, 100] and drag[-1] == ["up", 400, 300]
    assert sum(step[0] == "held" for step in drag) >= 5


def overlay(page, text, button):
    """A full-window notice over the page, as IBI's cookie notice is; its button takes it away."""
    page.evaluate("""([text, button]) => {
      const box = document.createElement("div");
      box.id = "notice";
      box.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:9";
      box.innerHTML = `<div style="position:absolute;bottom:0;width:100%;background:#fff"><p>${text}</p>
        <a href="#" style="margin:0 20px">מדיניות הפרטיות</a><button id=shut>${button}</button></div>`;
      box.querySelector("#shut").addEventListener("click", () => box.remove());
      document.body.append(box);
    }""", [text, button])


def test_a_cookie_notice_in_the_way_is_closed_first(page):
    overlay(page, "באתר זה נעשה שימוש בעוגיות לצורך תפעול, סטטיסטיקה ופרסום.", "סגירה")
    human.click(page.locator("#go"))
    assert page.locator("#notice").count() == 0
    assert page.evaluate("window.clicks").pop() == {"id": "go", "trusted": True, "inside": True}


def test_any_other_notice_in_the_way_is_left_alone(page):
    overlay(page, "Join our newsletter for weekly deals!", "Close")
    with pytest.raises(Exception, match="Timeout"):
        human.click(page.locator("#go"), timeout=1000)
    assert page.locator("#notice").count() == 1


class Redrawn:
    """A locator whose element the page redraws once, just as it is scrolled to (React pages do)."""

    def __init__(self, real):
        self.real, self.redrawn = real, False

    def __getattr__(self, name):
        return getattr(self.real, name)

    def scroll_into_view_if_needed(self, **kwargs):
        if not self.redrawn:
            from playwright.sync_api import Error
            self.redrawn = True
            raise Error("Element is not attached to the DOM")
        return self.real.scroll_into_view_if_needed(**kwargs)


def test_an_element_redrawn_while_it_is_reached_is_reached_again(page):
    human.click(Redrawn(page.locator("#go")))
    assert page.evaluate("window.clicks") == [{"id": "go", "trusted": True, "inside": True}]
