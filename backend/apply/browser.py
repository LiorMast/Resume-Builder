"""The app's own Chrome: one persistent profile, a form reader, human-paced fillers and challenge detection.

Everything here uses Playwright's sync API, so it belongs to the one thread that created the Browser (the worker).
"""
from __future__ import annotations

import os
import random
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page, sync_playwright

import humanbrowser
from backend.apply.answers import YES, match_option
from backend.apply.model import normalize
from backend.apply.timing import log
from humanbrowser import captchas, human
from humanbrowser.platforms import Lock

BUSY = "Another copy of the app is using the browser."
TYPE_LIMIT = 200          # longer answers are pasted (fill), shorter ones typed
OPTION_WAIT_MS = 3000     # how long a combobox may take to show its options
LOCK_FILE = "resume-builder.lock"
MAXIMIZE_WAIT_MS = 5000   # how long the desktop may take to maximize a window


class BrowserBusy(Exception):
    """Another process holds the browser profile."""


class FillError(Exception):
    """A field could not take its answer."""


class NotSent(FillError):
    """Submit could not be clicked (there is none, or it stays hidden or greyed out): nothing was sent."""


class DeadEnd(FillError):
    """Nothing done on this page could work (the job is closed, say): the message says why, and it isn't repaired."""


class AlreadySent(DeadEnd):
    """The site says you already applied to this job."""


def profile_dir() -> Path:
    """The browser profile folder (APPLY_BROWSER_DIR, else ~/.local/share/resume-builder/browser), private to you."""
    folder = Path(os.environ.get("APPLY_BROWSER_DIR") or Path.home() / ".local/share/resume-builder/browser")
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    return folder


def lock_profile(folder: Path) -> Lock:
    """Hold the profile for this process. Headless Chrome doesn't lock its profile, so the app does (the lock goes
    away with the process, so it can't go stale)."""
    try:
        return humanbrowser.lock_profile(folder, LOCK_FILE)
    except humanbrowser.ProfileBusy:
        raise BrowserBusy(BUSY) from None


def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def maximize(page: Page) -> bool:
    """Maximize the page's window, and wait until it is and the page has its new size: the desktop resizes it a moment
    later, and a click aimed before that lands somewhere else. False when it never gets there."""
    try:
        chrome = page.context.new_cdp_session(page)
        window = chrome.send("Browser.getWindowForTarget")
        states = ["normal"] if window["bounds"].get("windowState") in ("minimized", "fullscreen") else []
        for state in [*states, "maximized"]:  # Chrome maximizes only a normal window
            chrome.send("Browser.setWindowBounds", {"windowId": window["windowId"], "bounds": {"windowState": state}})
        size, steady = None, 0
        for _ in range(MAXIMIZE_WAIT_MS // 100):
            page.wait_for_timeout(100)
            now = page.evaluate("() => [innerWidth, innerHeight]")
            state = chrome.send("Browser.getWindowBounds", {"windowId": window["windowId"]})["bounds"].get("windowState")
            steady = steady + 1 if state == "maximized" and now == size else 0
            size = now
            if steady == 5:
                chrome.detach()
                return True
    except PlaywrightError:  # a window that can't be asked is used as it is
        pass
    return False


class Browser:
    """The app's Chrome with Playwright attached, started lazily and restarted when the visible/hidden choice
    changes. Chrome's own first tab stays open, so closing an application's tab never quits Chrome."""

    def __init__(self):
        self._playwright = None  # kept across launches
        self._session = None     # humanbrowser's Chrome with Playwright attached, holding the profile
        self._headed = None
        self.no_window = False   # the desktop shows no window (it is locked): finding out took 15 s, so it is kept

    def page(self, *, headed: bool) -> Page:
        if self._session is not None and (self._headed != headed or not self._session.alive()):
            self._session.close()  # the other choice was asked for, or Chrome is gone (you closed its window)
            self._session = None
        if self._session is None:
            if self._playwright is None:
                self._playwright = sync_playwright().start()
            try:
                session = humanbrowser.launch(profile_dir(), headed=headed, lock_file=LOCK_FILE,
                                              playwright=self._playwright)
            except humanbrowser.ProfileBusy as e:
                raise BrowserBusy(BUSY) from e
            except humanbrowser.StartFailed:
                self.no_window = self.no_window or headed
                raise
            self.no_window = self.no_window and not headed
            self._session, self._headed = session, headed  # from here on `kill` reaches it
            try:
                session.browser.new_browser_cdp_session().send("Browser.setDownloadBehavior", {"behavior": "deny"})
            except PlaywrightError:
                self._session = None
                session.close()
                raise
        page = self._session.new_page()
        if headed and not maximize(page):
            log.warning("the browser window did not maximize: going on with it as it is")
        return page

    def kill(self) -> None:
        """Stop the app's own Chrome at once, from any thread: a call stuck on a page that stopped answering then fails,
        and the next `page` starts Chrome again. Only the process: Playwright's objects belong to the thread that made
        them."""
        session = self._session  # read once: its own thread may let go of it meanwhile
        if session is not None and session.chrome is not None:
            session.chrome.process.kill()

    def close(self) -> None:
        if self._session is not None:
            self._session.close()
        if self._playwright is not None:
            self._playwright.stop()
        self._playwright = self._session = self._headed = None
        self.no_window = False


# Shared by the scripts below: visibility, text, and a control's label as a person reads it.
_JS_HELPERS = r"""
const visible = (el) => {
  if (!el || !el.getBoundingClientRect) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && el.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true});
};
const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
// the matching elements in page order, those inside open shadow roots (web components) included
const deepAll = (node, selector, out = []) => {
  for (const el of node.querySelectorAll("*")) {
    if (el.matches(selector)) out.push(el);
    if (el.shadowRoot) deepAll(el.shadowRoot, selector, out);
  }
  return out;
};
const textOf = (el) => {
  if (!el) return "";
  const copy = el.cloneNode(true);
  copy.querySelectorAll("input, select, textarea, option, [role=listbox], script, style").forEach((n) => n.remove());
  return clean(copy.textContent);
};
const byIds = (ids) => clean((ids || "").split(/\s+/).map((id) => textOf(document.getElementById(id))).join(" "));
const preceding = (el) => {
  let node = el;
  for (let depth = 0; node && depth < 4; depth++) {
    for (let sib = node.previousElementSibling; sib; sib = sib.previousElementSibling) {
      const t = textOf(sib);
      if (t) return t.slice(0, 200);
    }
    node = node.parentElement;
  }
  return "";
};
const labelOf = (el) => {
  for (const l of el.labels || []) { const t = textOf(l); if (t) return t; }
  const wrap = el.closest("label");
  return textOf(wrap) || byIds(el.getAttribute("aria-labelledby")) || clean(el.getAttribute("aria-label"))
    || clean(el.getAttribute("placeholder")) || preceding(el);
};
const codeBox = () => [...document.querySelectorAll("input")].find(
  (el) => visible(el) && /security code|verification code|one-time code|קוד אימות/i.test(labelOf(el)));
const shown = (el) => visible(el) || [...(el.labels || [])].some(visible)
  || (["file", "radio", "checkbox"].includes(el.type) && visible(el.parentElement))
  || (el.type === "file" && el.form && visible(el.form));  // a CV input behind a styled "attach" button
"""

FORM_READER_JS = "([within, mark]) => {" + _JS_HELPERS + r"""
const root = within ? deepAll(document, within)[0] : document;
if (!root) return [];
const HONEYPOT = /leave (this|it)( field)? (blank|empty)/i;
const unstar = (s) => s.replace(/^\s*\*+\s*|\s*\*+\s*$/g, "");
const starred = (s) => /\*/.test(s);
const slug = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "_").replace(/^_|_$/g, "") || "field";
const KINDS = {number: "number", date: "date", file: "file", checkbox: "checkbox"};
const SKIP = new Set(["hidden", "submit", "button", "image", "reset", "password"]);
const questions = [], used = new Set(), groups = new Set();
const unique = (id) => { let out = id, n = 2; while (used.has(out)) out = `${id}#${n++}`; used.add(out); return out; };
// counted the way Playwright finds it, through shadow roots: a web component can share its control's id
const only = (selector) => { try { return deepAll(document, selector).length === 1; } catch (e) { return false; } };
// A selector that still finds the control after the page re-creates it (React does): its id, its name, else our tag.
const stable = (el, tag, type, id) => {
  if (type === "radio") return `input[type=radio][name=${JSON.stringify(el.name)}]`;
  if (el.id && only(`#${CSS.escape(el.id)}`)) return `#${CSS.escape(el.id)}`;
  const named = el.name && `${tag}[name=${JSON.stringify(el.name)}]`;
  if (named && only(named)) return named;
  return `[data-rb-q=${JSON.stringify(id)}]`;
};
const controls = new Set(deepAll(root, "input, select, textarea, [role=combobox]"));
for (const el of controls) {
  const tag = el.tagName.toLowerCase(), type = (el.getAttribute("type") || "").toLowerCase();
  const role = (el.getAttribute("role") || "").toLowerCase();
  if (el.disabled || (tag === "input" && SKIP.has(type)) || el.closest("[aria-hidden=true]") || !shown(el)) continue;
  if (HONEYPOT.test(labelOf(el))) continue;  // a trap for bots: filling it marks the application as spam
  let label, kind, options = [], required = el.required || el.getAttribute("aria-required") === "true";
  let tagged = [el];
  if (type === "radio") {
    if (!el.name || groups.has(el.name)) continue;
    groups.add(el.name);
    tagged = [...(el.form || el.getRootNode()).querySelectorAll(`input[type=radio][name="${CSS.escape(el.name)}"]`)];
    const set = el.closest("fieldset"), group = el.closest("[role=radiogroup]");
    label = (set && textOf(set.querySelector("legend")))
      || (group && (byIds(group.getAttribute("aria-labelledby")) || clean(group.getAttribute("aria-label"))))
      || preceding(el.closest("label") || el);
    options = tagged.map((r) => labelOf(r) || r.value);
    required = required || tagged.some((r) => r.required)
      || (group && group.getAttribute("aria-required") === "true");
    kind = "choice";
  } else {
    label = labelOf(el);
    if (role === "combobox") {
      kind = "choice";
      const list = document.getElementById(el.getAttribute("aria-controls") || el.getAttribute("aria-owns") || "");
      if (list) options = [...list.querySelectorAll("[role=option]")].map(textOf).filter(Boolean);
    } else if (tag === "textarea") kind = "long_text";
    else if (tag === "select") {
      kind = el.multiple ? "multi_choice" : "choice";
      options = [...el.options].filter((o) => o.value !== "").map((o) => clean(o.label || o.text));
    } else kind = KINDS[type] || "text";
  }
  required = Boolean(required) || starred(label);
  label = unstar(label);
  const id = unique(el.getAttribute("name") || el.id || slug(label));
  if (mark) for (const t of tagged) t.setAttribute("data-rb-q", id);
  questions.push({id, label, kind, required, options, name: el.getAttribute("name") || "",
                  accept: type === "file" ? (el.getAttribute("accept") || "") : "",
                  locator: stable(el, tag, type, id)});
}
return questions;
}"""

_CHALLENGE_JS = "() => {" + _JS_HELPERS + r"""
const unanswered = (el) => !(el.querySelector("[name=cf-turnstile-response]") || {}).value;
if ([...document.querySelectorAll("input[type=password]")].some(visible)) return "login";
if ([...document.querySelectorAll(".cf-turnstile")].some((el) => visible(el) && unanswered(el))) return "captcha";
if (codeBox()) return "code";
return "";
}"""

_ERRORS_JS = "() => {" + _JS_HELPERS + r"""
const out = [];
for (const el of deepAll(document, "[role=alert], .error, .field-error")) {
  if (visible(el) && textOf(el)) out.push(textOf(el));
}
for (const el of deepAll(document, "[aria-invalid=true]")) {
  if (shown(el) && labelOf(el)) out.push(labelOf(el));
}
return [...new Set(out)];
}"""

_OPTIONS_JS = "() => {" + _JS_HELPERS + r"""
const out = [];
// an option inside a web component shows text slotted in from that component: read it there
const optionText = (o) => {
  for (let el = o; el; el = el.getRootNode().host) { const t = textOf(el); if (t) return t; }
  return "";
};
for (const o of deepAll(document, "[role=option]")) {
  o.removeAttribute("data-rb-opt");
  if (visible(o)) { o.setAttribute("data-rb-opt", String(out.length)); out.push(optionText(o)); }
}
return out;
}"""

_CODE_INPUT_JS = "() => {" + _JS_HELPERS + r"""
document.querySelectorAll("[data-rb-code]").forEach((el) => el.removeAttribute("data-rb-code"));
const box = codeBox();
if (box) box.setAttribute("data-rb-code", "1");
return Boolean(box);
}"""

_RADIO_LABELS_JS = "(els) => {" + _JS_HELPERS + "return els.map((e) => labelOf(e) || e.value); }"
_ELEMENT_JS = ("(e) => ({tag: e.tagName.toLowerCase(), type: (e.getAttribute('type') || '').toLowerCase(), "
               "role: (e.getAttribute('role') || '').toLowerCase()})")


def element(control: Locator) -> dict:
    """What a control is: its {tag, type, role}, in lower case."""
    return control.evaluate(_ELEMENT_JS)


def read_form(frame: Frame, within: str = "", mark: bool = True) -> list[dict]:
    """The questions of the frame's visible form controls (inside the element `within` selects, when given), in page
    order, web components' shadow roots included. Each control is tagged data-rb-q, which also finds one that has no
    id or name of its own; without `mark` nothing is written into the page."""
    return frame.evaluate(FORM_READER_JS, [within, mark])


_BLOCKS_JS = "(sel) => {" + _JS_HELPERS + r"""
return [...document.querySelectorAll(sel.block)].filter((b) => b.checkVisibility()).map((b) => {
  const title = sel.title ? b.querySelector(sel.title) : null;
  const group = sel.buttons ? b.querySelector(sel.buttons) : null;
  return {key: sel.key ? b.getAttribute(sel.key) || "" : "",
          label: title ? textOf(title).replace(/^[*✱\s]+|[*✱\s]+$/g, "") : "",
          required: !!title && (title.matches(sel.required) || !!title.querySelector(sel.required)),
          buttons: group ? [...group.querySelectorAll("button")].filter(visible).map((x) => clean(x.innerText)) : [],
          ids: [...new Set([...b.querySelectorAll("[data-rb-q]")].map((c) => c.getAttribute("data-rb-q")))]};
}); }"""


def read_blocks(frame: Frame, *, block: str, title: str, required: str, key: str = "", buttons: str = "") -> list[dict]:
    """The questions as the page groups them: each block (one question: its title and its controls) gives one question
    titled by the block; a block's group of buttons (Yes / No) or of checkboxes is one question with those options;
    controls outside every block (autofill helpers and the like) are left out. `key` names a block attribute holding
    the field's name, a stable id; `required` matches the title, or a mark inside it, of a required question."""
    found = {q["id"]: q for q in read_form(frame)}  # also tags each control with data-rb-q
    out = []
    sel = {"block": block, "title": title, "required": required, "key": key, "buttons": buttons}
    for b in frame.evaluate(_BLOCKS_JS, sel):
        inside = [found[i] for i in b["ids"] if i in found]
        if not inside and not b["buttons"]:
            continue
        where = f'[{key}="{b["key"]}"]' if b["key"] else f'{block}:has({inside[0]["locator"]})'
        qid = b["key"] or inside[0]["id"]
        base = {"id": qid, "label": b["label"], "required": b["required"], "name": qid, "accept": ""}
        if b["buttons"]:
            yes_no = sorted(normalize(x) for x in b["buttons"]) == ["no", "yes"]
            out.append({**base, "kind": "yes_no" if yes_no else "choice", "options": b["buttons"],
                        "locator": f"{where} {buttons}"})
        elif len(inside) > 1 and all(q["kind"] == "checkbox" for q in inside):  # tick the ones that apply
            out.append({**base, "kind": "multi_choice", "options": [q["label"] for q in inside], "locator": where})
        elif len(inside) == 1:
            q = inside[0]
            out.append({**q, "id": qid, "name": b["key"] or q["name"], "label": b["label"] or q["label"],
                        "required": b["required"] or q["required"]})
        else:
            out += inside
    return out


_VALUES_JS = "() => {" + _JS_HELPERS + r"""
const out = [];
// a search box keeps its pick beside it, not in it: the nearest text around it that isn't its label
const besides = (el, label) => {
  for (let node = el.parentElement, i = 0; node && i < 4; node = node.parentElement, i++) {
    const t = textOf(node);
    if (t) return t === label ? "" : t.slice(0, 200);
  }
  return "";
};
const CONTROLS = "input, select, textarea, [role=combobox], button[aria-haspopup=listbox], "
  + "[aria-pressed=true], [aria-checked=true], [data-automation-id=selectedItem]";
for (const el of deepAll(document, CONTROLS)) {
  const tag = el.tagName.toLowerCase(), type = (el.getAttribute("type") || "").toLowerCase();
  if (["hidden", "submit", "button", "image", "reset", "password"].includes(type) && tag === "input") continue;
  if (!shown(el)) continue;
  let label = labelOf(el), value = "", ticked = false;
  if (tag === "input" && type === "checkbox") { ticked = el.checked; value = ticked ? "Yes" : ""; }
  else if (tag === "input" && type === "radio") {
    if (!el.checked) continue;
    const set = el.closest("fieldset");
    value = label || el.value;
    label = (set && textOf(set.querySelector("legend"))) || preceding(el.closest("label") || el);
  } else if (tag === "input" && type === "file") value = [...el.files].map((f) => f.name).join(", ");
  else if (tag === "select") value = [...el.selectedOptions].filter((o) => o.value).map((o) => clean(o.text)).join(", ");
  else if (tag === "input" || tag === "textarea") {
    value = el.value || (el.getAttribute("role") === "combobox" ? besides(el, label) : "");
  } else if (el.matches("[aria-pressed=true], [aria-checked=true]")) { ticked = true; value = "Yes"; label = textOf(el) || label; }
  else value = textOf(el);
  if (value) out.push({qid: el.getAttribute("data-rb-q") || "", label, value, ticked});
}
return out;
}"""


def read_values(frame: Frame) -> list[dict]:
    """What the frame's visible controls hold: {qid (its question, once read), label, value, ticked}. Empty ones and
    password boxes are left out; a ticked box says "Yes"."""
    return frame.evaluate(_VALUES_JS)


# None while nothing was asked there, or it has not been answered yet; 0 when no answer came
_REPLY_JS = """(end) => performance.getEntriesByType("resource")
  .filter((e) => new URL(e.name).pathname.endsWith(end)).at(-1)?.responseStatus ?? null"""


def reply_status(frame: Frame, path_end: str) -> int | None:
    """The HTTP status the frame's page last got from an address whose path ends so: 0 for no answer, None when there
    was nothing to answer yet. For sites that thank you whatever their server said."""
    return frame.evaluate(_REPLY_JS, path_end)


_HTML_JS = r"""() => {
const VOID = /^(area|base|br|col|embed|hr|img|input|link|meta|source|track|wbr)$/;
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const dump = (n) => {
  if (n.nodeType === 3) return /^(SCRIPT|STYLE)$/.test(n.parentNode?.nodeName) ? n.data : esc(n.data);
  if (n.nodeType !== 1) return "";
  const tag = n.localName, secret = tag === "input" && n.type === "password";
  const attrs = [...n.attributes].filter((a) => !(secret && a.name === "value")).map((a) => ` ${a.name}="${esc(a.value)}"`);
  const shadow = n.shadowRoot
    ? `<template shadowrootmode="open">${[...n.shadowRoot.childNodes].map(dump).join("")}</template>` : "";
  return `<${tag}${attrs.join("")}>` + (VOID.test(tag) ? "" : `${shadow}${[...n.childNodes].map(dump).join("")}</${tag}>`);
};
return "<!DOCTYPE html>\n" + dump(document.documentElement);
}"""


def page_html(frame: Frame) -> str:
    """The frame's page as it is now, web components' shadow roots included, without what password boxes hold."""
    return frame.evaluate(_HTML_JS)


def best_frame(page: Page) -> Frame:
    """The frame holding the form: the one with the most questions, the main document on ties."""
    best, most = page.main_frame, -1
    for frame in page.frames:
        try:
            count = len(read_form(frame))
        except PlaywrightError:  # a frame that went away or refuses scripts
            continue
        if count > most:
            best, most = frame, count
    return best


def frame_with(page: Page, selector: str) -> Frame | None:
    """The first frame of the page showing an element that matches the selector."""
    for frame in page.frames:
        try:
            if frame.locator(selector).filter(visible=True).count():
                return frame
        except PlaywrightError:  # a frame that went away while loading
            continue
    return None


def open_with(page: Page, button: Locator, shows: str, wait_ms: int) -> bool:
    """Press `button` (once it is on the page) and wait for what it opens, an element matching `shows`, for up to
    `wait_ms`. False when that never showed."""
    pressed = False
    for _ in range(max(1, wait_ms // 500)):
        if frame_with(page, shows):
            return True
        if not pressed and button.count():
            human.click(button.first)
            pressed = True
        page.wait_for_timeout(500)
    return False


def window_shot(page: Page) -> bytes:
    """A screenshot of what the window shows, that the page can't notice (hiding the caret writes a style into it)."""
    return page.screenshot(caret="initial")


def form_shot(page: Page, frame: Frame) -> bytes:
    """A screenshot of the form: its iframe alone when it has one (a cross-site iframe paints only once
    scrolled into view, so a full-page shot can show it blank), else the whole page."""
    if frame != page.main_frame:
        try:
            return frame.frame_element().screenshot()
        except PlaywrightError:  # the frame went away, e.g. after a submit
            pass
    return page.screenshot(full_page=True)


def tick(control: Locator, checked: bool = True) -> None:
    """Check (or uncheck) a checkbox or radio; a styled one hidden behind its label is clicked through the label."""
    if control.is_checked() == checked:
        return
    if control.is_visible():
        human.click(control)
        if control.is_checked() != checked:  # a page that took the click elsewhere: Playwright makes sure
            control.set_checked(checked)
    else:
        control.evaluate("(e) => ((e.labels && e.labels[0]) || e.closest('label') || e).click()")


def type_text(control: Locator, value: str) -> None:
    human.click(control)
    control.fill("")
    if len(value) <= TYPE_LIMIT:
        human.type_keys(control, value)
    else:
        control.fill(value)


def _visible_options(frame: Frame) -> list[str]:
    try:  # any visible option (pages keep hidden ones too, such as a phone field's country list)
        frame.locator("[role=option]").filter(visible=True).first.wait_for(state="visible", timeout=OPTION_WAIT_MS)
    except PlaywrightError:
        return []
    return frame.evaluate(_OPTIONS_JS)


def combobox_options(frame: Frame, control: Locator) -> list[str]:
    """The options of a combobox that lists them only once opened: it is opened, read and closed again."""
    human.click(control)
    options = _visible_options(frame)
    control.press("Escape")
    return options


def starting_with(value: str, options: list[str]) -> str | None:
    """For a search box: the first option that starts with what was typed ("Israel" → "Israel +972")."""
    typed = normalize(value)
    return next((o for o in options if normalize(o) == typed or normalize(o).startswith(typed + " ")), None)


def _pick_option(frame: Frame, control: Locator, editable: bool, value: str, label: str, loose: bool) -> None:
    """Open the combobox and click the option for `value`; a search box (`editable`) is typed into first when the
    option isn't listed. `loose` (the question's options weren't known ahead) also takes an option starting with it."""
    human.click(control)
    options = _visible_options(frame)
    choice = match_option(value, options)
    if choice is None and editable:
        human.type_keys(control, value)
        frame.page.wait_for_timeout(500)
        options = _visible_options(frame)
        choice = match_option(value, options) or (starting_with(value, options) if loose else None)
    if choice is None:
        control.press("Escape")
        raise FillError(f"No option “{value}” for “{label}”")
    human.click(frame.locator(f'[data-rb-opt="{options.index(choice)}"]'))


def _choose_in(group: Locator, values: list[str], label: str) -> None:
    """Pick options inside a group: the buttons whose text matches (Yes / No buttons), else the boxes whose label does."""
    options = group.get_by_role("button").filter(visible=True)
    if options.count():
        texts, pick = [t.strip() for t in options.all_inner_texts()], human.click
    else:
        options = group.locator("input[type=checkbox], input[type=radio]")
        texts, pick = options.evaluate_all(_RADIO_LABELS_JS), tick
    for value in values:
        choice = match_option(value, texts)
        if choice is None:
            raise FillError(f"No option “{value}” for “{label}”")
        pick(options.nth(texts.index(choice)))


def fill_answer(frame: Frame, question: dict, answer: dict, files: dict[str, Path]) -> None:
    """Put one answer into its control, at a person's pace; empty answers are left alone."""
    value = answer.get("value")
    if value in ("", None, []):
        return
    controls = frame.locator(question["locator"])
    control = controls.first
    info = element(control)
    label = question.get("label", "")
    values = value if isinstance(value, list) else [str(value)]
    if info["type"] == "file":
        if values[0] not in files:
            raise FillError(f"No file for “{label}”")
        control.set_input_files(str(files[values[0]]))
    elif info["type"] == "checkbox":
        tick(control, normalize(values[0]) in YES)
    elif info["type"] == "radio":
        labels = controls.evaluate_all(_RADIO_LABELS_JS)
        choice = match_option(values[0], labels)
        if choice is None:
            raise FillError(f"No option “{values[0]}” for “{label}”")
        tick(controls.nth(labels.index(choice)))
    elif info["tag"] == "select":
        control.select_option(label=values if isinstance(value, list) else values[0])
    elif info["role"] == "combobox":
        for v in values:
            _pick_option(frame, control, info["tag"] == "input", v, label, loose=not question.get("options"))
    elif info["tag"] not in ("input", "textarea") and question.get("options"):  # a group: one button or box per option
        _choose_in(control, values, label)
    elif info["type"] in ("date", "tel"):  # a phone widget may turn a typed "+" into opening its country list
        control.fill(values[0])
        control.blur()  # moving on, as a person would: some fields check or reformat what was typed when left
    else:
        type_text(control, ", ".join(values))
        control.blur()
    frame.page.wait_for_timeout(random.uniform(150, 400))


def detect_challenge(page: Page) -> str:
    """"login" (a password is asked for: see signin.py; the app never makes an account for you, and a captcha beside it
    is part of that), "captcha" (a picture puzzle, or a captcha box not ticked yet), "code" (an emailed code is asked
    for), or "" when none shows."""
    found = set()
    for frame in page.frames:
        try:
            found.add(frame.evaluate(_CHALLENGE_JS))
        except PlaywrightError:
            continue
    if "login" in found:
        return "login"
    if "captcha" in found or captchas.pending(page):  # boxes and puzzles by their frames, also in shadow roots
        return "captcha"
    return "code" if "code" in found else ""


def code_input(page: Page) -> tuple[Frame, Locator] | None:
    """The box asking for an emailed verification code, and its frame, when the page shows one."""
    for frame in page.frames:
        try:
            if frame.evaluate(_CODE_INPUT_JS):
                return frame, frame.locator("[data-rb-code]")
        except PlaywrightError:
            continue
    return None


def page_text(page: Page) -> str:
    """The visible text of every frame of the page."""
    texts = []
    for frame in page.frames:
        try:
            texts.append(frame.evaluate("() => document.body ? document.body.innerText : ''"))
        except PlaywrightError:
            continue
    return "\n".join(texts)


def form_errors(frame: Frame) -> list[str]:
    """The error messages the form shows, and the labels of fields marked invalid."""
    return frame.evaluate(_ERRORS_JS)
