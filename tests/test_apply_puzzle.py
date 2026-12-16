"""Picture puzzles: stand-ins served at the real puzzles' addresses, answered by scripted models (no AI is called)."""
import pytest

pytest.importorskip("playwright.sync_api")

from backend.apply import browser, puzzle  # noqa: E402
from tests.test_apply_captcha import _open, chromium  # noqa: E402,F401  (the module's Chromium)
from tools.llm import LLMRequestError  # noqa: E402

pytestmark = pytest.mark.browser
BFRAME = "https://www.google.com/recaptcha/api2/bframe?hl=en&k=test"
CHALLENGE = "https://newassets.hcaptcha.com/captcha/v1/abc/static/hcaptcha.html#frame=challenge&id=0&sitekey=test"


# a clicked square is marked while its new picture comes (as reCAPTCHA does), then shows one without the bus
NEW_PICTURE = ("clicked.add(Number(td.id)); td.classList.add('rc-imageselect-dynamic-selected'); setTimeout(() => { "
               "td.classList.remove('rc-imageselect-dynamic-selected'); td.style.background = 'gray'; }, 400);")


def _squares_page(instruction: str, replaced: bool) -> str:
    """A reCAPTCHA-like 3×3 puzzle; squares 2 and 6 show the bus. Solved when exactly those are chosen (or, when
    clicked squares get new pictures, once both were clicked)."""
    cells = "".join(
        ("<tr>" if i % 3 == 0 else "") + f'<td id={i} class="rc-imageselect-tile" style="width:90px;height:90px;'
        f'background:hsl({i * 40},60%,60%)"></td>' + ("</tr>" if i % 3 == 2 else "") for i in range(9))
    return f"""<body style="margin:0;font-family:sans-serif">
<div class="rc-imageselect-desc-wrapper">{instruction}</div>
<table><tbody>{cells}</tbody></table>
<button id="recaptcha-verify-button">Verify</button>
<script>
const WANT = new Set([1, 5]), clicked = new Set();
for (const td of document.querySelectorAll("td")) td.onclick = () => {{
  {NEW_PICTURE if replaced else "td.classList.toggle('rc-imageselect-tileselected');"}
}};
document.getElementById("recaptcha-verify-button").onclick = () => {{
  const chosen = {"clicked" if replaced
                  else "new Set([...document.querySelectorAll('.rc-imageselect-tileselected')].map((t) => Number(t.id)))"};
  const right = chosen.size === WANT.size && [...WANT].every((i) => chosen.has(i));
  if (right) parent.postMessage("solved", "*");
  document.querySelectorAll("td").forEach((t) => t.classList.remove("rc-imageselect-tileselected"));
  clicked.clear();
}};
</script></body>"""


def _picture_page(instruction: str) -> str:
    """An hCaptcha-like puzzle: a 400×300 picture with a red square at (100-160, 60-120) and a blue one at (300-360,
    200-260). Solved once the red square is clicked, or for a drag puzzle once it is carried onto the blue one."""
    return f"""<body style="margin:0;font-family:sans-serif">
<h2 class="prompt-text">{instruction}</h2>
<canvas width=400 height=300></canvas>
<div class="button-submit" role=button style="width:80px;height:30px">Verify</div>
<script>
const canvas = document.querySelector("canvas"), g = canvas.getContext("2d");
g.fillStyle = "#cde"; g.fillRect(0, 0, 400, 300); g.fillStyle = "red"; g.fillRect(100, 60, 60, 60);
g.fillStyle = "blue"; g.fillRect(300, 200, 60, 60);
const on = (e, x, y) => e.offsetX >= x && e.offsetX <= x + 60 && e.offsetY >= y && e.offsetY <= y + 60;
const wantsDrag = /drag/i.test(document.querySelector(".prompt-text").textContent);
let hit = false, picked = false, dropped = false;
canvas.onclick = (e) => {{ hit = hit || on(e, 100, 60); }};
canvas.onmousedown = (e) => {{ picked = on(e, 100, 60); }};
canvas.onmouseup = (e) => {{ dropped = dropped || (picked && on(e, 300, 200)); }};
document.querySelector(".button-submit").onclick = () => {{
  if (wantsDrag ? dropped : hit) parent.postMessage("solved", "*");
}};
</script></body>"""


def _grid_page(closes_itself: bool = False) -> str:
    """hCaptcha's other kind: an example picture and nine tiles to pick from; solved when tiles 3, 5 and 7 are picked
    and Verify is pressed (or, when it closes itself, as soon as they are picked: its page empties at once)."""
    tiles = "".join(f'<div class="task" role=button style="height:100px;background:#{i}{i}{i}">{i}</div>' for i in range(1, 10))
    return f"""<body style="margin:0;font-family:sans-serif">
<h2 class="prompt-text">Find vehicles with the same number of wheels as the example</h2>
<div class="task-grid" style="display:grid;grid-template-columns:repeat(3,100px);gap:4px">{tiles}</div>
<div class="button-submit" role=button style="width:80px;height:30px">Verify</div>
<script>
const picked = new Set();
const check = () => {{ if ([...picked].sort().join() === "3,5,7") parent.postMessage("solved", "*"); }};
document.querySelectorAll(".task").forEach((t, i) => {{
  t.onclick = () => {{
    picked.add(i + 1);
    if ({str(closes_itself).lower()} && picked.size === 3) {{ check(); document.body.innerHTML = ""; }}
  }};
}});
document.querySelector(".button-submit").onclick = check;
</script></body>"""


def _host(src: str) -> str:
    """The page holding the puzzle's frame; it hides the frame once the puzzle says it was solved."""
    return (f'<iframe src="{src}" style="width:420px;height:460px;border:0"></iframe>'
            '<script>addEventListener("message", (e) => { if (e.data === "solved") '
            'document.querySelector("iframe").style.visibility = "hidden"; });</script>')


class Model:
    """A scripted vision model: each answer in turn (an exception is raised); records the prompts and pictures."""

    def __init__(self, *answers):
        self.answers, self.prompts, self.pictures = list(answers), [], []

    def complete_json(self, *, system, user, schema, max_tokens, images=()):
        self.prompts.append(user)
        self.pictures += images
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, {}


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(puzzle, "SETTLE_MS", 300)
    monkeypatch.setattr(puzzle, "SHOW_MS", 100)


def _models(monkeypatch, **models):
    monkeypatch.setattr(puzzle, "_models", lambda: models)
    return models


def _squares(chromium, instruction="Select all images with <strong>a bus</strong>", replaced=False):
    return _open(chromium, _host(BFRAME), {BFRAME.split("?")[0]: _squares_page(instruction, replaced)})


def test_squares_are_numbered_shown_and_clicked(chromium, monkeypatch):
    models = _models(monkeypatch, Nemotron=Model({"squares": [2, 6]}), Gemini=Model())
    page = _squares(chromium)
    try:
        assert browser.detect_challenge(page) == "captcha"
        assert puzzle.solve(page) == "Solved the picture puzzle with Nemotron."
        assert browser.detect_challenge(page) == ""
    finally:
        page.close()
    asked = models["Nemotron"]
    assert '"Select all images with a bus"' in asked.prompts[0] and "1 to 9" in asked.prompts[0]
    assert asked.pictures[0].startswith(b"\x89PNG") and models["Gemini"].prompts == []


def test_after_a_wrong_round_the_next_model_leads(chromium, monkeypatch):
    models = _models(monkeypatch, Nemotron=Model({"squares": [3]}), Claude=Model({"squares": [4]}),
                     Gemini=Model({"squares": [2, 6]}))
    page = _squares(chromium)
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Nemotron, Claude and Gemini."
    finally:
        page.close()
    assert len(models["Nemotron"].prompts) == len(models["Claude"].prompts) == len(models["Gemini"].prompts) == 1


def test_claude_answers_after_nemotron_and_before_gemini(chromium, monkeypatch):
    models = _models(monkeypatch, Nemotron=Model(LLMRequestError("NVIDIA HTTP 500")),
                     Claude=Model({"squares": [2, 6]}), Gemini=Model())
    page = _squares(chromium)
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Claude."
    finally:
        page.close()
    assert models["Gemini"].prompts == []


def test_claude_code_is_asked_when_it_is_installed(monkeypatch):
    monkeypatch.setattr(puzzle, "CLAUDE_CODE", "claude")
    monkeypatch.setattr(puzzle.shutil, "which", lambda name: f"/usr/bin/{name}")
    claude = puzzle._models()["Claude"]
    assert claude.command == "/usr/bin/claude" and claude.timeout == puzzle.AI_TIMEOUT


def test_a_model_that_fails_is_passed_over(chromium, monkeypatch):
    _models(monkeypatch, Nemotron=Model(LLMRequestError("NVIDIA HTTP 500")), Gemini=Model({"squares": [2, 6]}))
    page = _squares(chromium)
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Gemini."
    finally:
        page.close()


def test_new_pictures_are_looked_at_until_none_is_left(chromium, monkeypatch):
    models = _models(monkeypatch, Nemotron=Model({"squares": [2]}, {"squares": [6]}, {"squares": []}))
    page = _squares(chromium, "Select all images with <strong>a bus</strong> Click verify once there are none left.",
                    replaced=True)
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Nemotron."
    finally:
        page.close()
    assert len(models["Nemotron"].prompts) == 3


def test_after_enough_wrong_rounds_the_puzzle_is_left_for_you(chromium, monkeypatch):
    models = _models(monkeypatch, Nemotron=Model(*[{"squares": [1]}] * 9), Gemini=Model(*[{"squares": [1]}] * 9))
    page = _squares(chromium)
    try:
        assert puzzle.solve(page) == "" and browser.detect_challenge(page) == "captcha"
    finally:
        page.close()
    assert len(models["Nemotron"].prompts) + len(models["Gemini"].prompts) == puzzle.ROUNDS


def test_a_picture_is_clicked_where_gemini_points(chromium, monkeypatch):
    models = _models(monkeypatch, Nemotron=Model(), Claude=Model(), Gemini=Model({"points": [{"x": 325, "y": 300}]}))
    page = _open(chromium, _host(CHALLENGE), {CHALLENGE.split("#")[0]: _picture_page("Click the red square")})
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Gemini."
    finally:
        page.close()
    assert '"Click the red square"' in models["Gemini"].prompts[0]
    assert models["Claude"].prompts == models["Nemotron"].prompts == []


def test_claude_points_before_nemotron(chromium, monkeypatch):
    models = _models(monkeypatch, Gemini=Model(LLMRequestError("Gemini HTTP 429")), Nemotron=Model(),
                     Claude=Model({"points": [{"x": 325, "y": 300}]}))
    page = _open(chromium, _host(CHALLENGE), {CHALLENGE.split("#")[0]: _picture_page("Click the red square")})
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Claude."
    finally:
        page.close()
    assert models["Nemotron"].prompts == []


def test_hcaptcha_tiles_are_numbered_and_clicked(chromium, monkeypatch):
    models = _models(monkeypatch, Gemini=Model({"squares": [3, 5, 7]}))
    page = _open(chromium, _host(CHALLENGE), {CHALLENGE.split("#")[0]: _grid_page()})
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Gemini."
    finally:
        page.close()
    asked = models["Gemini"]
    assert '"Find vehicles with the same number of wheels as the example"' in asked.prompts[0]
    assert "1 to 9" in asked.prompts[0] and asked.pictures[0].startswith(b"\x89PNG")


def test_a_puzzle_that_closes_itself_once_answered_is_solved(chromium, monkeypatch):
    _models(monkeypatch, Gemini=Model({"squares": [3, 5, 7]}))
    page = _open(chromium, _host(CHALLENGE), {CHALLENGE.split("#")[0]: _grid_page(closes_itself=True)})
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Gemini."
    finally:
        page.close()


def test_a_picture_that_goes_away_while_it_is_measured_is_looked_at_again(chromium, monkeypatch):
    from playwright.sync_api import Locator
    _models(monkeypatch, Gemini=Model(*[{"points": [{"x": 325, "y": 300}]}] * 9))
    monkeypatch.setattr(Locator, "bounding_box", lambda self, **kwargs: None)  # as when it has just been hidden
    page = _open(chromium, _host(CHALLENGE), {CHALLENGE.split("#")[0]: _picture_page("Click the red square")})
    try:
        assert puzzle.solve(page) == ""  # not a crash: each round counts as wrong, then it is left for you
    finally:
        page.close()


def test_a_piece_is_dragged_where_the_model_says(chromium, monkeypatch):
    move = {"from": {"x": 325, "y": 300}, "to": {"x": 825, "y": 767}}  # the red square's middle onto the blue one's
    models = _models(monkeypatch, Gemini=Model({"moves": [move]}))
    page = _open(chromium, _host(CHALLENGE),
                 {CHALLENGE.split("#")[0]: _picture_page("Please drag the red square onto the blue one")})
    try:
        assert puzzle.solve(page) == "Solved the picture puzzle with Gemini."
    finally:
        page.close()
    assert '"Please drag the red square onto the blue one"' in models["Gemini"].prompts[0]


def test_without_a_vision_model_nothing_is_tried(chromium, monkeypatch):
    _models(monkeypatch)
    page = _squares(chromium)
    try:
        assert puzzle.solve(page) == ""
    finally:
        page.close()
