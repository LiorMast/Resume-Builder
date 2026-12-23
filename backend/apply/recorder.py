"""Recorded macros. Playwright's recorder (codegen) writes a Python script of what you did; the script is read with
`ast` and never run. What it did becomes steps the app replays with its own code, values become field-bank
placeholders, and passwords are left out. Also: signing in to a site in the app's browser, so recordings need none.
"""
from __future__ import annotations

import ast
import copy
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

from playwright.sync_api import Page

from backend import store
from backend.apply import bank, browser
from backend.apply.browser import BrowserBusy, FillError
from humanbrowser import chrome, human

__all__ = ["PASSWORD_WARNING", "FillError", "RecorderUnavailable", "bind_values", "clean_steps", "parse_codegen",
           "recording", "run_steps", "step_target", "start_recording", "start_sign_in"]

PASSWORD_WARNING = "A password step was left out: use Sign in to a site instead."
NO_DISPLAY = "Recording needs the desktop: start the app from your desktop session."
WINDOW_OPEN = "A recording or sign-in window is already open: close it first."
BROWSER_BUSY = "The browser is busy with an application: try again in a minute."
NOTHING = "Nothing was recorded."

ACTIONS = ("goto", "click", "dblclick", "fill", "press", "check", "uncheck", "select", "upload", "wait", "popup")
TARGETLESS = ("goto", "popup")
SUBMIT_ACTIONS = ("click", "dblclick", "press")
WAIT_MS = 30_000     # how long a step waits for its element
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
PAGE_NAME = re.compile(r"^page\d*$")
# a password box by its type, name or label: "password", "passcode", "סיסמה", or the short "pass", "passwd", "pwd"
PASSWORD = re.compile(r"password|passcode|סיסמ|(?<![a-z])(?:pass|passwd|pwd)(?![a-z])")

# codegen's method → step action; codegen's locator method → the target part's "by"
_ACTIONS = {"click": "click", "dblclick": "dblclick", "fill": "fill", "press": "press", "check": "check",
            "uncheck": "uncheck", "select_option": "select", "set_input_files": "upload"}
_LOCATORS = {"get_by_role": "role", "get_by_label": "label", "get_by_text": "text", "get_by_placeholder": "placeholder",
             "get_by_test_id": "test_id", "get_by_alt_text": "alt_text", "get_by_title": "title", "locator": "css"}
BYS = tuple(_LOCATORS.values())
_PART_KEYS = {"name": str, "exact": bool, "nth": int, "has_text": str, "has_text_re": str}


class RecorderUnavailable(Exception):
    """Recording or signing in can't start now; the message says why."""


# ---------------------------------------------------------------- reading codegen output (never running it)
class _Unsupported(Exception):
    pass


def _literal(node: ast.AST):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        raise _Unsupported from None


def _args(call: ast.Call) -> tuple[list, dict]:
    if any(k.arg is None for k in call.keywords) or any(isinstance(a, ast.Starred) for a in call.args):
        raise _Unsupported
    return [_literal(a) for a in call.args], {k.arg: k.value for k in call.keywords}


def _one_text(call: ast.Call) -> str:
    args, kwargs = _args(call)
    if len(args) != 1 or kwargs or not isinstance(args[0], str):
        raise _Unsupported
    return args[0]


def _chain(node: ast.AST) -> tuple[str, list[tuple[str, ast.Call | None]]]:
    """`page.get_by_label("x").first.fill("y")` → ("page", [("get_by_label", call), ("first", None), ("fill", call)])."""
    links = []
    while True:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            links.append((node.func.attr, node))
            node = node.func.value
        elif isinstance(node, ast.Attribute):
            links.append((node.attr, None))
            node = node.value
        elif isinstance(node, ast.Name):
            return node.id, links[::-1]
        else:
            raise _Unsupported


def _part(method: str, call: ast.Call) -> dict:
    args, kwargs = _args(call)
    by = _LOCATORS[method]
    allowed = {"role": {"name", "exact"}, "css": set()}.get(by, {"exact"})
    if len(args) != 1 or not isinstance(args[0], str) or set(kwargs) - allowed:
        raise _Unsupported
    part = {"by": by, "value": args[0]}
    if "name" in kwargs:
        part["name"] = _literal(kwargs["name"])
    if "exact" in kwargs:
        part["exact"] = _literal(kwargs["exact"])
    if not isinstance(part.get("name", ""), str) or not isinstance(part.get("exact", False), bool):
        raise _Unsupported
    return part


def _regex(node: ast.AST) -> str:
    """The pattern of `re.compile(r"...")` (no flags)."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "compile"
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "re"):
        raise _Unsupported
    return _one_text(node)


def _filter(parts: list[dict], call: ast.Call) -> None:
    args, kwargs = _args(call)
    if args or set(kwargs) != {"has_text"} or not parts or {"nth", "has_text", "has_text_re"} & set(parts[-1]):
        raise _Unsupported
    node = kwargs["has_text"]
    if isinstance(node, ast.Call):
        parts[-1]["has_text_re"] = _regex(node)
    elif isinstance(text := _literal(node), str):
        parts[-1]["has_text"] = text
    else:
        raise _Unsupported


def _nth(parts: list[dict], n) -> None:
    if not parts or "nth" in parts[-1] or not isinstance(n, int) or isinstance(n, bool):
        raise _Unsupported
    parts[-1]["nth"] = n


def _locate(links: list[tuple[str, ast.Call | None]]) -> tuple[list[str], list[dict]]:
    """Frames (CSS of each iframe, outermost first) and the target's locator parts."""
    frames, parts = [], []
    for method, call in links:
        if method in _LOCATORS and call is not None:
            parts.append(_part(method, call))
        elif method == "frame_locator" and call is not None and not parts:
            frames.append(_one_text(call))
        elif method == "content_frame" and call is None and len(parts) == 1 and set(parts[0]) == {"by", "value"} \
                and parts[0]["by"] == "css":
            frames.append(parts.pop()["value"])
        elif method in ("first", "last") and call is None:
            _nth(parts, 0 if method == "first" else -1)
        elif method == "nth" and call is not None:
            args, kwargs = _args(call)
            if len(args) != 1 or kwargs:
                raise _Unsupported
            _nth(parts, args[0])
        elif method == "filter" and call is not None:
            _filter(parts, call)
        else:
            raise _Unsupported
    return frames, parts


def _step(action: str, page: str, frames=(), target=(), value: str = "") -> dict:
    return {"action": action, "page": page, "frames": list(frames), "target": list(target), "value": value}


class _Reader:
    def __init__(self, source: str):
        self.source = source
        self.steps: list[dict] = []
        self.unsupported: list[str] = []
        self.pages: set[str] = set()

    def line(self, node: ast.AST) -> str:
        return (ast.get_source_segment(self.source, node) or ast.unparse(node)).strip()

    def walk(self, body: list[ast.stmt]) -> None:
        for node in body:
            try:
                self.statement(node)
            except _Unsupported:
                self.unsupported.append(self.line(node))

    def statement(self, node: ast.stmt) -> None:
        if isinstance(node, ast.Import):
            if any(alias.name != "re" for alias in node.names):
                raise _Unsupported
        elif isinstance(node, ast.ImportFrom):
            if node.module != "playwright.sync_api":
                raise _Unsupported
        elif isinstance(node, ast.FunctionDef) and node.name == "run":
            self.walk(node.body)
        elif isinstance(node, ast.With) and len(node.items) == 1:
            self.with_block(node)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            self.assignment(node.targets[0].id, node.value)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            self.call(node.value)
        else:
            raise _Unsupported

    def with_block(self, node: ast.With) -> None:
        item = node.items[0]
        expr = item.context_expr
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "sync_playwright":
            self.walk(node.body)
            return
        base, links = _chain(expr)
        name = item.optional_vars.id.removesuffix("_info") if isinstance(item.optional_vars, ast.Name) else ""
        if base not in self.pages or [m for m, _ in links] != ["expect_popup"] or links[0][1].args \
                or links[0][1].keywords or not PAGE_NAME.match(name) or name in self.pages:
            raise _Unsupported
        self.steps.append(_step("popup", base, value=name))
        self.pages.add(name)
        self.walk(node.body)

    def assignment(self, name: str, value: ast.AST) -> None:
        if name in ("browser", "context"):
            return  # codegen's launch and new_context
        if name == "page" and not self.pages and _chain(value) == ("context", [("new_page", value)]) and not value.args:
            self.pages.add(name)
            return
        if name in self.pages and isinstance(value, ast.Attribute) and value.attr == "value" \
                and isinstance(value.value, ast.Name) and value.value.id == f"{name}_info":
            return  # `page1 = page1_info.value` after its popup block
        raise _Unsupported

    def call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id == "run":
            return
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call) \
                and isinstance(node.func.value.func, ast.Name) and node.func.value.func.id == "expect":
            self.expectation(node)
            return
        base, links = _chain(node)
        method, call = links[-1]
        if base in ("context", "browser") and [m for m, _ in links] == ["close"]:
            return
        if base not in self.pages:
            raise _Unsupported
        if len(links) == 1 and method == "close" and not call.args and not call.keywords:
            return  # a tab you closed: replaying needs no closing
        if len(links) == 1 and method == "goto":
            self.steps.append(_step("goto", base, value=_one_text(call)))
            return
        action = _ACTIONS.get(method)
        if action is None or call is None:
            raise _Unsupported
        frames, target = _locate(links[:-1])
        if not target:
            raise _Unsupported
        args, kwargs = _args(call)
        if kwargs:
            raise _Unsupported
        if action in ("click", "dblclick", "check", "uncheck"):
            if args:
                raise _Unsupported
            value = ""
        elif action == "upload" and len(args) == 1 and isinstance(args[0], list) and args[0] \
                and all(isinstance(a, str) for a in args[0]):
            value = args[0][0]
        elif len(args) == 1 and isinstance(args[0], str):
            value = args[0]
        else:
            raise _Unsupported
        self.steps.append(_step(action, base, frames, target, value))

    def expectation(self, node: ast.Call) -> None:
        """`expect(<locator>).to_be_visible()` and the other assertions: wait until that element shows."""
        assertion = node.func.attr
        inner = node.func.value
        if not assertion.startswith(("to_", "not_to_")) or len(inner.args) != 1 or inner.keywords:
            raise _Unsupported
        base, links = _chain(inner.args[0])
        if base not in self.pages:
            raise _Unsupported
        frames, target = _locate(links)
        if not target:
            raise _Unsupported
        self.steps.append(_step("wait", base, frames, target))


def parse_codegen(source: str) -> tuple[list[dict], list[str]]:
    """The steps of a codegen script and the lines that can't be replayed. Only parsed, never executed."""
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return [], [f"The recording could not be read: {e.msg} (line {e.lineno})."]
    reader = _Reader(source)
    reader.walk(tree.body)
    return reader.steps, reader.unsupported


# ---------------------------------------------------------------- checking steps sent back by the app
def _clean_part(part, where: str) -> dict:
    if not isinstance(part, dict) or part.get("by") not in BYS or not isinstance(part.get("value"), str) \
            or not part["value"]:
        raise ValueError(f"{where}: each target part needs 'by' (one of {', '.join(BYS)}) and a 'value'.")
    out = {"by": part["by"], "value": part["value"]}
    for key, kind in _PART_KEYS.items():
        if key in part:
            v = part[key]
            if not isinstance(v, kind) or (kind is int and isinstance(v, bool)):
                raise ValueError(f"{where}: '{key}' must be {kind.__name__}.")
            out[key] = v
    if "has_text" in out and "has_text_re" in out:
        raise ValueError(f"{where}: use 'has_text' or 'has_text_re', not both.")
    if "has_text_re" in out:
        try:
            re.compile(out["has_text_re"])
        except re.error as e:
            raise ValueError(f"{where}: 'has_text_re' is not a valid pattern ({e}).") from None
    return out


def clean_steps(raw) -> list[dict]:
    """Steps checked to be ones `run_steps` can replay (ValueError with a message for the user)."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("'steps' must be a list of steps.")
    pages, out = {"page"}, []
    for i, step in enumerate(raw, 1):
        where = f"Step {i}"
        if not isinstance(step, dict) or step.get("action") not in ACTIONS:
            raise ValueError(f"{where}: the action must be one of {', '.join(ACTIONS)}.")
        action, page, value = step["action"], step.get("page", "page"), step.get("value", "")
        frames, target = step.get("frames", []), step.get("target", [])
        if page not in pages:
            raise ValueError(f"{where} is on a page no earlier step opened: {page!r}.")
        if not isinstance(value, str):
            raise ValueError(f"{where}: 'value' must be text.")
        if not isinstance(frames, list) or not all(isinstance(f, str) and f for f in frames):
            raise ValueError(f"{where}: 'frames' must be a list of CSS selectors.")
        if not isinstance(target, list):
            raise ValueError(f"{where}: 'target' must be a list of locator parts.")
        target = [_clean_part(p, where) for p in target]
        if action in TARGETLESS and (target or frames):
            raise ValueError(f"{where}: a {action} step has no target.")
        if action not in TARGETLESS and not target:
            raise ValueError(f"{where} needs a target.")
        if action == "goto" and not value.lower().startswith(("http://", "https://")):
            raise ValueError(f"{where}: go to an http:// or https:// address.")
        if action == "popup":
            if not PAGE_NAME.match(value) or value in pages:
                raise ValueError(f"{where}: name the new tab page1, page2…")
            pages.add(value)
        step = _step(action, page, frames, target, value)
        if action == "fill" and _is_password(step):
            raise ValueError(f"{where} types into a password box: use Sign in to a site instead.")
        out.append(step)
    return out


# ---------------------------------------------------------------- values → field bank placeholders
def _is_password(step: dict) -> bool:
    text = " ".join([*step["frames"], *(str(v) for part in step["target"] for v in part.values())]).casefold()
    return bool(PASSWORD.search(text))


def bind_values(steps: list[dict], fields: list[dict], profile: dict) -> tuple[list[dict], list[dict], list[str]]:
    """Typed values that are a bank field's value become `{{key}}` and every upload `{{resume}}`; password fills are
    dropped. Returns the steps, the values left as typed (`{"step": i, "value": v}`) and warnings."""
    keys: dict[str, str] = {}
    for field in fields:
        value = bank.value_of(field, profile).strip()
        if value and field["key"] not in bank.SPECIAL:
            keys.setdefault(value, field["key"])
    out, literals, warnings = [], [], []
    for step in copy.deepcopy(steps):
        if step["action"] == "fill" and _is_password(step):
            if PASSWORD_WARNING not in warnings:
                warnings.append(PASSWORD_WARNING)
            continue
        value = step["value"].strip()
        if step["action"] == "upload":
            step["value"] = "{{resume}}"
        elif step["action"] in ("fill", "select") and value and not PLACEHOLDER.fullmatch(value):
            if value in keys:
                step["value"] = "{{" + keys[value] + "}}"
            else:
                literals.append({"step": len(out), "value": step["value"]})
        out.append(step)
    return out, literals, warnings


# ---------------------------------------------------------------- replaying steps
def _fill_in(text: str, values: dict[str, str | list[str]]) -> str:
    def value(m: re.Match) -> str:
        if m.group(1) not in values:
            raise FillError(f"There is no value for “{m.group(1)}”: add it to the field bank.")
        v = values[m.group(1)]
        return ", ".join(v) if isinstance(v, list) else str(v)
    return PLACEHOLDER.sub(value, text)


def step_target(page: Page, step: dict):
    """The locator of what a step acts on."""
    scope = page
    for css in step["frames"]:
        scope = scope.frame_locator(css)
    found = None
    for part in step["target"]:
        base = scope if found is None else found
        kw = {"exact": part["exact"]} if "exact" in part else {}
        if part["by"] == "role":
            found = base.get_by_role(part["value"], **kw, **({"name": part["name"]} if "name" in part else {}))
        elif part["by"] == "css":
            found = base.locator(part["value"])
        else:
            found = getattr(base, f"get_by_{part['by']}")(part["value"], **kw)
        if "has_text" in part:
            found = found.filter(has_text=part["has_text"])
        if "has_text_re" in part:
            found = found.filter(has_text=re.compile(part["has_text_re"]))
        if "nth" in part:
            found = found.nth(part["nth"])
    return found


def _act(page: Page, step: dict, values: dict, files: dict[str, Path]) -> None:
    action, value = step["action"], step["value"]
    text = _fill_in(value, values) if action in ("goto", "fill", "select") else value  # a missing value fails first
    if action == "goto":
        page.goto(text, wait_until="domcontentloaded")
        return
    target = step_target(page, step)
    if action == "wait":
        target.wait_for(state="visible", timeout=WAIT_MS)
    elif action == "click":
        human.click(target, timeout=WAIT_MS)
    elif action in ("dblclick", "check", "uncheck"):
        getattr(target, action)(timeout=WAIT_MS)
    elif action == "fill":
        target.wait_for(state="visible", timeout=WAIT_MS)
        browser.type_text(target, text)
    elif action == "press":
        target.press(value, timeout=WAIT_MS)
    elif action == "select":
        target.select_option(text, timeout=WAIT_MS)
    elif action == "upload":
        path = files.get(value.strip())
        if path is None:
            raise FillError(f"There is no file for “{value}”.")
        target.set_input_files(path, timeout=WAIT_MS)


def run_steps(page: Page, steps: list[dict], values: dict[str, str | list[str]], files: dict[str, Path], *,
              start: int = 0, stop: int | None = None) -> Page:
    """Replay steps[start:stop] from `page`; returns the page they ended on (a tab a step opened, perhaps). A step on a
    tab opened before `start` runs on `page`, which is where the earlier part ended."""
    pages, current, popup = {"page": page}, page, None
    for step in steps[start:stop]:
        on = pages.get(step["page"], page)
        if step["action"] == "popup":
            popup = step["value"]
            continue
        if popup:
            with on.expect_popup(timeout=WAIT_MS) as info:
                _act(on, step, values, files)
            current = pages[popup] = info.value
            current.wait_for_load_state("domcontentloaded")
            popup = None
        else:
            _act(on, step, values, files)
            current = on
        current.wait_for_timeout(random.uniform(150, 400))
    return current


# ---------------------------------------------------------------- the recorder and sign-in windows
_recordings: dict[str, dict] = {}
_window = threading.Lock()  # one recorder or sign-in window at a time


def _command(kind: str, url: str, out: Path | None) -> list[str]:
    """The recorder is Playwright's (on the app's browser, so the profile never changes hands between versions);
    the sign-in window is the app's Chrome as a person would open it, so sites (Google too) let you sign in."""
    profile = browser.profile_dir()
    if kind == "codegen":
        channel = chrome.find().channel
        return [sys.executable, "-m", "playwright", "codegen", "--target", "python",
                *(["--channel", channel] if channel else []), "--user-data-dir", str(profile), "-o", str(out), url]
    return chrome.command(profile, headed=True, debug=False, url=url)


def bank_and_profile() -> tuple[list[dict], dict]:
    return bank.load(), store.data().profile or {}


def _open_window(kind: str, url: str, out: Path | None, on_exit) -> None:
    """Start the recorder or a plain browser window on the app's profile. The worker lets go of the browser first,
    and the app holds the profile until the window closes; then `on_exit(stderr)` runs and the worker carries on."""
    from backend.apply import worker  # here: the worker's driver imports the recipes, which import this module

    if not browser.has_display():
        raise RecorderUnavailable(NO_DISPLAY)
    if not _window.acquire(blocking=False):
        raise RecorderUnavailable(WINDOW_OPEN)
    lock = None
    try:
        if not worker.release_browser():
            raise RecorderUnavailable(BROWSER_BUSY)
        try:
            lock = browser.lock_profile(browser.profile_dir())
        except BrowserBusy as e:
            raise RecorderUnavailable(str(e)) from None
        proc = subprocess.Popen(_command(kind, url, out), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                text=True)
    except BaseException:
        if lock is not None:
            lock.release()
        worker.resume_browser()
        _window.release()
        raise

    def wait() -> None:
        try:
            _, err = proc.communicate()
            on_exit(err or "")
        finally:
            lock.release()
            worker.resume_browser()
            _window.release()

    threading.Thread(target=wait, name=f"apply-{kind}", daemon=True).start()


def start_recording(url: str) -> str:
    """Open Playwright's recorder on `url`; returns the recording's id for `recording()`."""
    folder = Path(tempfile.mkdtemp(prefix="resume-builder-recording-"))  # private to you (0700)
    out = folder / "recording.py"
    rec_id = uuid.uuid4().hex[:12]

    def finished(err: str) -> None:
        try:
            if not out.exists() or not out.read_text().strip():
                _recordings[rec_id] = {"status": "error", "url": url, "error": NOTHING + (f" {err.strip()[-300:]}"
                                                                                          if err.strip() else "")}
                return
            steps, unsupported = parse_codegen(out.read_text())
            steps, literals, warnings = bind_values(steps, *bank_and_profile())
            _recordings[rec_id] = {"status": "done", "url": url, "steps": steps, "literals": literals,
                                   "warnings": warnings, "unsupported": unsupported}
        except Exception as e:  # the recording is lost either way; say why
            _recordings[rec_id] = {"status": "error", "url": url, "error": f"The recording could not be read: {e}"}
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    _recordings[rec_id] = {"status": "recording", "url": url}
    try:
        _open_window("codegen", url, out, finished)
    except BaseException:
        del _recordings[rec_id]
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return rec_id


def recording(rec_id: str) -> dict | None:
    """{"status": "recording" | "done" | "error", "url", and when done "steps", "literals", "warnings",
    "unsupported"; or "error"}."""
    got = _recordings.get(rec_id)
    return copy.deepcopy(got) if got is not None else None


def start_sign_in(url: str) -> None:
    """Open the app's browser on `url` so you can sign in; the profile keeps the session. Nothing is recorded."""
    _open_window("open", url, None, lambda err: None)
