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
