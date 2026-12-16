"""Picture puzzles, solved with a vision model. reCAPTCHA's squares ("Select all images with a bus"): the squares are
numbered on a screenshot and the model names the ones to click. hCaptcha's pictures ("Find the item used in sports"):
the model gives the point to click. Only the puzzle's picture and its instruction are sent.

NVIDIA's Nemotron Omni answers squares first (fast, and as right as Gemini when tried); Google's Gemini answers click
points first (it placed them exactly, Nemotron 30-60 px off). The other model answers when the first fails, and goes
first after a round the first got wrong. A puzzle of another kind (drag a piece), or still unsolved after ROUNDS wrong
answers, is left for you.
"""
from __future__ import annotations

import io
import os
import re
import shutil
from typing import Callable

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page

from backend.apply import captcha, human
from tools.llm import ClaudeCodeClient, NvidiaClient, call_json, make_client

OMNI = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
CLAUDE_CODE = "claude"  # the Claude Code command, looked up on PATH
NEMOTRON, CLAUDE, GEMINI = "Nemotron", "Claude", "Gemini"
SOLVED = "Solved the picture puzzle with {by}."
ROUNDS = 4            # wrong answers before the puzzle is left for you
STEPS = 12            # button presses in all (a puzzle can have several pages)
LOOKS = 4             # looks at a "none left" puzzle while new pictures replace the clicked ones
SETTLE_MS = 2500      # the verdict coming back after a press of the button
REPLACE_WAIT_MS = 10_000  # a clicked square's new picture takes about 4-5 s to come
SHOW_MS = 1000        # and a moment to show
AI_TIMEOUT = 30       # seconds per answer: a puzzle expires after about two minutes
GONE_MS = 5000        # a square, picture or button not shown by then has gone with its puzzle
MAX_POINTS = 6

SYSTEM = "You solve the picture puzzle a website shows, from a screenshot of it. Answer exactly as asked."
SQUARES = {"type": "object", "additionalProperties": False, "required": ["squares"],
           "properties": {"squares": {"type": "array", "items": {"type": "integer"}}}}
_XY = {"type": "object", "additionalProperties": False, "required": ["x", "y"],
       "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}}}
POINTS = {"type": "object", "additionalProperties": False, "required": ["points"],
          "properties": {"points": {"type": "array", "items": _XY}}}
MOVES = {"type": "object", "additionalProperties": False, "required": ["moves"],
         "properties": {"moves": {"type": "array", "items": {
             "type": "object", "additionalProperties": False, "required": ["from", "to"],
             "properties": {"from": _XY, "to": _XY}}}}}
ACROSS = "as x and y from 0 to 1000 across the picture (0, 0 is its top-left corner)"
DRAG = re.compile(r"\b(drag|slide|move)\b", re.I)

Ask = Callable[[bytes, str, dict], dict]


class _NoAnswer(Exception):
    """No model gave an answer."""


def _models() -> dict:
    """The vision models set up here, by name; new for each puzzle, so a Gemini model passed over as busy or
    out of quota is tried again next time."""
    found = {}
    if os.environ.get("NVIDIA_API_KEY"):
        found[NEMOTRON] = NvidiaClient(os.environ["NVIDIA_API_KEY"], models=[OMNI], thinking=False,
                                       timeout=AI_TIMEOUT, max_retries=1, max_waits=2)
    if claude := shutil.which(CLAUDE_CODE):  # signed in as you are there
        found[CLAUDE] = ClaudeCodeClient(claude, timeout=AI_TIMEOUT)
    if os.environ.get("GEMINI_API_KEY"):
        gemini = make_client("gemini")
        # no retries: a busy model (HTTP 503, or no reply in time) passes at once to the next Gemini model
        gemini.timeout, gemini.max_retries = AI_TIMEOUT, 0
        found[GEMINI] = gemini
    return found


def _ask(models: dict, order: list[str], picture: bytes, prompt: str, schema: dict) -> tuple[dict, str]:
    """The first answer in `order`, and the name of the model that gave it."""
    for name in order:
        try:
            reply, _ = call_json(models[name], system=SYSTEM, user=prompt, schema=schema, max_tokens=4000,
                                 images=(picture,))
            return reply, name
        except (RuntimeError, ValueError, OSError):  # an error, a refusal, a reply that isn't JSON: the next model
            continue
    raise _NoAnswer


def _text(locator: Locator) -> str:
    return re.sub(r"\s+", " ", locator.inner_text()).strip() if locator.count() else ""


def _numbered(frame: Frame, squares: Locator, count: int) -> bytes:
    """A screenshot of the puzzle with each square's number in its top-left corner."""
    owner = frame.frame_element()
    try:
        where, shot = owner.bounding_box(), owner.screenshot()
    finally:
        owner.dispose()
    image = Image.open(io.BytesIO(shot)).convert("RGB")
    scale = image.width / where["width"]  # a high-DPI screen shoots more pixels than the page has
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(size=int(16 * scale))
    for i in range(count):
        box = squares.nth(i).bounding_box()
        if box:
            x, y = (box["x"] - where["x"]) * scale, (box["y"] - where["y"]) * scale
            draw.rectangle([x + 2 * scale, y + 2 * scale, x + 26 * scale, y + 22 * scale], fill="black")
            draw.text((x + 6 * scale, y + 3 * scale), str(i + 1), fill="white", font=font)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _squares(page: Page, frame: Frame, ask: Ask, tiles: str = "td.rc-imageselect-tile",
             says: str = ".rc-imageselect-desc-wrapper") -> bool:
    """Click the squares (reCAPTCHA's, by default) that show what the instruction names. False when this isn't a
    square puzzle."""
    squares = frame.locator(tiles)
    count = squares.count()
    if not count:
        return False
    instruction = _text(frame.locator(says).first)
    replaced = "none left" in instruction.lower()  # clicked squares get new pictures until none shows it
    for _ in range(LOOKS if replaced else 1):
        chosen = {i for i in range(count) if "tileselected" in (squares.nth(i).get_attribute("class") or "")}
        prompt = (f'This picture puzzle says: "{instruction}". Its squares are numbered 1 to {count} (the number '
                  "is in each square's top-left corner)."
                  + (" The squares are parts of one picture: name every square that shows any part of it, even a "
                     "small edge." if count > 9 else "")
                  + (f" Squares {', '.join(str(i + 1) for i in sorted(chosen))} are already selected." if chosen else "")
                  + " Which squares show it? Answer an empty list when none do.")
        picks = [n - 1 for n in ask(_numbered(frame, squares, count), prompt, SQUARES).get("squares", [])
                 if isinstance(n, int) and 1 <= n <= count and n - 1 not in chosen]
        for i in dict.fromkeys(picks):
            human.click(squares.nth(i), GONE_MS)
        if not picks:
            break
        if replaced:
            _new_pictures(page, frame)
    return True


def _new_pictures(page: Page, frame: Frame) -> None:
    """Wait for the clicked squares' new pictures: a square waiting for one is marked dynamic-selected."""
    try:
        frame.locator("td.rc-imageselect-dynamic-selected").first.wait_for(state="detached", timeout=REPLACE_WAIT_MS)
    except PlaywrightError:
        pass  # still waiting: the next look shows what there is
    page.wait_for_timeout(SHOW_MS)


def _hcaptcha(page: Page, frame: Frame, ask: Ask) -> bool:
    """hCaptcha: tiles to pick (with an example picture), or one picture to click or drag on."""
    return _squares(page, frame, ask, ".task-grid .task", ".prompt-text") or _picture(page, frame, ask)


def _picture(page: Page, frame: Frame, ask: Ask) -> bool:
    """Click the spots on the picture that the instruction asks for, or drag the piece where it says. False when there
    is no picture."""
    picture = frame.locator("canvas").filter(visible=True).first
    instruction = _text(frame.locator(".prompt-text").first)
    if not picture.count() or not instruction:
        return False
    box = picture.bounding_box()
    if not box:  # hidden since it was found: the puzzle is changing
        raise PlaywrightError("The puzzle's picture went away.")
    shot = picture.screenshot(timeout=GONE_MS)

    def at(point: dict) -> tuple[float, float]:  # 0-1000 across the picture → the page
        return (box["x"] + min(max(point["x"], 0), 1000) / 1000 * box["width"],
                box["y"] + min(max(point["y"], 0), 1000) / 1000 * box["height"])

    if DRAG.search(instruction):
        prompt = (f'This picture puzzle says: "{instruction}". Give each drag it asks for (usually one): "from" is the '
                  f'middle of the piece to pick up, "to" is where its middle should end up, {ACROSS}.')
        moves = [m for m in ask(shot, prompt, MOVES).get("moves", [])
                 if isinstance(m, dict) and _point(m.get("from")) and _point(m.get("to"))]
        for move in moves[:MAX_POINTS]:
            human.drag(page, *at(move["from"]), *at(move["to"]))
        return True
    prompt = (f'This picture puzzle says: "{instruction}". Give the point to click on each thing it asks for '
              f"(usually one), {ACROSS}.")
    for point in [p for p in ask(shot, prompt, POINTS).get("points", []) if _point(p)][:MAX_POINTS]:
        human.click_at(page, *at(point))
    return True


def _point(value) -> bool:
    return isinstance(value, dict) and isinstance(value.get("x"), int) and isinstance(value.get("y"), int)


# kind → how its puzzle is answered, its button (Next / Skip / Verify), and the order the models are asked in
SHAPES = {
    "recaptcha": (_squares, "#recaptcha-verify-button", [NEMOTRON, CLAUDE, GEMINI]),
    "hcaptcha": (_hcaptcha, ".button-submit", [GEMINI, CLAUDE, NEMOTRON]),
}


def _names(names: list[str]) -> str:
    """"A", "A and B", "A, B and C"."""
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def solve(page: Page) -> str:
    """Solve the picture puzzle the page shows. Returns what solved it, for the log, or "" when it is left for you."""
    models = _models()
    if not models:
        return ""
    wrong, answered = 0, []
    for _ in range(STEPS):
        found = captcha.puzzle(page)
        if found is None:
            done = answered and not captcha.pending(page)
            return SOLVED.format(by=_names(list(dict.fromkeys(answered)))) if done else ""
        kind, frame = found
        play, button, order = SHAPES[kind]
        order = [name for name in order if name in models]
        order = order[wrong % len(order):] + order[:wrong % len(order)]  # after a wrong round, the next one leads

        def ask(picture: bytes, prompt: str, schema: dict) -> dict:
            reply, name = _ask(models, order, picture, prompt, schema)
            answered.append(name)
            return reply

        try:
            if not play(page, frame, ask):
                return ""
            pressed = _text(frame.locator(button)).lower()
            human.click(frame.locator(button), GONE_MS)
        except _NoAnswer:
            return ""
        except PlaywrightError:  # the puzzle went away under us (solved, it may be) or changed: look again
            pressed = ""
        page.wait_for_timeout(SETTLE_MS)
        if pressed not in ("next", "skip") and captcha.puzzle(page):
            wrong += 1
            if wrong >= ROUNDS:
                return ""
    return ""
