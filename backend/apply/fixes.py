"""Fixes for an application that failed, as the self-repair (healing.py) tries them.

A fix is {kind, answers, seen, …}: `answers` are changed answers ([{qid, value}], shown to you before anything is
sent), `seen` what a run with it put on the form beyond your answers and you were shown. By kind:
- "steps" adds steps, in the recorded macros' format, around what the recipe does: {after_open, fields: [{qid,
  selector, steps}], after_fill and next: [{form_page, steps}], submit};
- "code" runs a rewritten recipe in the recipe's place: {path}, a file in the report's folder.
"""
from __future__ import annotations

import re
import types
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page

from backend.apply import browser, recorder, sites
from backend.apply.answers import YES
from backend.apply.browser import FillError, NotSent
from backend.apply.codecheck import Refused, check, same_site
from backend.apply.model import normalize
from backend.apply.sites.generic import APPLY_TEXTS, SUBMIT_TEXTS, settle
from backend.apply.sites.recipe import Recipe

FIND_MS = 10_000  # how long a step's target may take to show
VALUE = "{{value}}"
RESUME = "{{resume}}"


# ---------------------------------------------------------------- checking what Claude proposes
def _steps(raw: list, where: str, url: str, *, answers: bool = False) -> list[dict]:
    """The steps as run_steps takes them, or Refused. Only a question's own steps (`answers`) may type or choose, and
    only its answer: what the form is told goes through the fix's `answers`, which you are shown."""
    if not raw:
        return []
    try:
        steps = recorder.clean_steps(raw)
    except ValueError as e:
        raise Refused(f"{where}: {e}") from None
    for step in steps:
        action, value = step["action"], step["value"]
        if action == "popup":
            raise Refused(f"{where}: steps stay in the form's own tab.")
        if action == "goto" and not same_site((urlsplit(value).hostname or "").casefold(), url):
            raise Refused(f"{where}: a goto step stays on the form's own site.")
        if action in ("fill", "select") and not (answers and value == VALUE):
            raise Refused(f"{where}: a {action} step only takes {VALUE}, in a question's own steps.")
        if action == "upload" and value != RESUME:
            raise Refused(f"{where}: an upload step only takes {RESUME}.")
    return steps


def build(kind: str, reply: dict, *, url: str, original: str = "", path: str | Path = "") -> dict:
    """The fix in Claude's reply, checked (Refused says what is wrong with it). For "code", `path` is where the code
    will be kept and `original` the recipe it was rewritten from."""
    answers = [{"qid": a["qid"], "value": a["value"]} for a in reply.get("answers") or []]
    if kind == "code":
        check(reply["code"], original=original, url=url)
        return {"kind": "code", "path": str(path), "answers": answers}
    submit = _steps(reply["submit"], "submit", url)
    if submit and not any(s["action"] in recorder.SUBMIT_ACTIONS for s in submit):
        raise Refused("submit: no step clicks or presses anything, so nothing would be sent.")
    fix = {"kind": "steps", "answers": answers, "after_open": _steps(reply["after_open"], "after_open", url),
           "fields": [{**f, "steps": _steps(f["steps"], f"fields, {f['qid']}", url, answers=True)}
                      for f in reply["fields"]],
           **{name: [{**p, "steps": _steps(p["steps"], name, url)} for p in reply[name]] for name in ("after_fill", "next")},
           "submit": submit}
    if not any(fix[k] for k in fix if k != "kind"):
        raise Refused("the fix changes nothing.")
    return fix


# ---------------------------------------------------------------- the repaired recipe
# what a click or a key press on this element would do: the words on its button, and whether it sends the form
_SENDS_JS = r"""(e, key) => {
  const b = e.closest("button, input, a, [role=button]") || e;
  const picks = e.getAttribute("role") === "combobox" || e.hasAttribute("aria-autocomplete")
    || e.hasAttribute("aria-haspopup") || e.hasAttribute("data-uxi-widget-type");
  const typed = key !== "" && e.matches("input, select");
  return {text: (b.innerText || b.value || b.getAttribute("aria-label") || "").trim(),
          button: b.matches("[type=submit], [type=image]"), enter: typed && /^enter$/i.test(key) && !!e.form && !picks,
          acts: key === "" || /^(enter| |space)$/i.test(key) && !typed};
}"""


def _filled_in(steps: list[dict], value: str) -> list[dict]:
    """The steps with {{value}} in the names and texts they look for replaced by the answer."""
    def part(p: dict) -> dict:
        texts = ("name", "has_text", *(() if p["by"] == "css" else ("value",)))
        return {k: v.replace(VALUE, value) if k in texts else v for k, v in p.items()}
    return [{**s, "target": [part(p) for p in s["target"]]} for s in steps]


class _Repairs:
    """A recipe with a fix's steps added: mixed into the recipe's own class, so all it doesn't touch stays as it was."""
    fix: dict
    _form_page = 1

    def open(self, page: Page, url: str) -> Frame:
        steps = self.fix["after_open"]
        try:
            frame = super().open(page, url)
        except (FillError, PlaywrightError):
            if not steps:
                raise  # else the steps go on from where the recipe got stuck
        if not steps:
            return frame
        self._do(page, steps, sending=lambda does: re.search(SUBMIT_TEXTS, does["text"], re.I)
                 and not re.search(APPLY_TEXTS, does["text"], re.I))
        settle(page)
        return browser.best_frame(page)

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        fields = {f["qid"]: f for f in self.fix["fields"]}
        moved = [{**q, "locator": fields.get(q["id"], {}).get("selector") or q["locator"]} for q in questions]
        by_steps = {qid for qid, f in fields.items() if f["steps"]}
        super().fill(frame, moved, [a for a in answers if a["qid"] not in by_steps], files)
        for answer in answers:
            value = answer.get("value")
            for v in (value if isinstance(value, list) else [value]) if answer["qid"] in by_steps else []:
                if v:
                    self._do(frame.page, _filled_in(fields[answer["qid"]]["steps"], str(v)), {"value": str(v)}, files)
        self._do(frame.page, self._here("after_fill"))

    def next_page(self, frame: Frame) -> bool:
        if steps := self._here("next"):
            self._do(frame.page, steps, sending=lambda does: re.search(SUBMIT_TEXTS, does["text"], re.I))
            settle(frame.page)
            went = True
        else:
            went = super().next_page(frame)
        self._form_page += went
        return went

    def submit(self, frame: Frame) -> None:
        if not self.fix["submit"]:
            return super().submit(frame)
        acted = False  # once something was clicked, the form may have been sent
        for step in self.fix["submit"]:
            try:
                self._find(frame.page, step)
                recorder.run_steps(frame.page, [step], {}, {})
            except (FillError, PlaywrightError) as e:
                raise (FillError if acted else NotSent)(str(e)) from e
            acted = acted or step["action"] in recorder.SUBMIT_ACTIONS

    def _here(self, name: str) -> list[dict]:
        return [s for p in self.fix[name] if p["form_page"] == self._form_page for s in p["steps"]]

    @staticmethod
    def _find(page: Page, step: dict):
        """What the step acts on, once it shows (an upload's own control is often hidden)."""
        if step["action"] == "goto":
            return None
        target = recorder.step_target(page, step)
        try:
            target.first.wait_for(state="attached" if step["action"] == "upload" else "visible", timeout=FIND_MS)
        except PlaywrightError:
            what = ", ".join(str(v) for p in step["target"] for v in p.values())
            raise FillError(f"The fix's {step['action']} step found nothing: {what}") from None
        return target.first

    def _do(self, page: Page, steps: list[dict], values: dict | None = None, files: dict | None = None,
            sending=lambda does: does["button"] or re.search(SUBMIT_TEXTS, does["text"], re.I)) -> None:
        """Run steps on the way to Submit: one that would send the form (`sending` says) is not taken."""
        for step in steps:
            target = self._find(page, step)
            if step["action"] in recorder.SUBMIT_ACTIONS:
                does = target.evaluate(_SENDS_JS, step["value"] if step["action"] == "press" else "")
                if does["enter"] or (does["acts"] and sending(does)):
                    raise FillError(f"The fix would have sent the form before its Submit: “{does['text'] or step['value']}”")
            recorder.run_steps(page, [step], values or {}, files or {})


def _loaded(path: str, original: str, url: str) -> Recipe:
    """The rewritten recipe in a file, checked again: the file may have changed since."""
    code = Path(path).read_text(encoding="utf-8")
    check(code, original=original, url=url)
    module = types.ModuleType("rewritten_recipe")
    try:
        exec(compile(code, path, "exec"), module.__dict__)  # the check above is what lets this through
    except Exception as e:  # its own mistake: a name that doesn't exist, a base class that isn't there
        raise Refused(f"it does not load: {type(e).__name__}: {e}") from e
    if not isinstance(module.RECIPE, Recipe):
        raise Refused("its RECIPE is not a recipe")
    return module.RECIPE


def repaired(recipe: Recipe, fix: dict | None, url: str) -> Recipe:
    """The recipe as the fix leaves it, for one run. It keeps the recipe's key and name: the log goes by them."""
    if not fix:
        return recipe
    if fix["kind"] == "code":
        new = _loaded(fix["path"], sites.source(recipe)[1], url)
        new.key, new.name = recipe.key, recipe.name
        return new
    new = object.__new__(type(f"Repaired{type(recipe).__name__}", (_Repairs, type(recipe)), {}))
    new.__dict__.update(recipe.__dict__, fix=fix)
    return new


# ---------------------------------------------------------------- what the form holds against your answers
def _same(held: str, answer: str) -> bool:
    """Whether the form's value says the answer: the same words, one's words within the other's, or a number's end."""
    h, a = normalize(held), normalize(answer)
    if not h or not a:
        return h == a
    if f" {h} " in f" {a} " or f" {a} " in f" {h} ":
        return True
    h, a = re.sub(r"\D", "", held), re.sub(r"\D", "", answer)
    return min(len(h), len(a)) >= 6 and (a.endswith(h) or h.endswith(a.lstrip("0")))


def _texts(answer: dict) -> list[str]:
    value = answer["value"]
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def _explained(item: dict, labels: dict[str, str], answers: list[dict]) -> bool:
    own = [a for a in answers if item["qid"] and a["qid"].rpartition(":")[2] == item["qid"]] \
        or [a for a in answers if normalize(labels.get(a["qid"], "")) == normalize(item["label"])]
    if item["ticked"]:
        return any(normalize(t) in YES for a in own for t in _texts(a)) \
            or any(_same(item["label"], t) for a in answers for t in _texts(a))
    texts = [t for a in own or answers for t in _texts(a)]
    return "{{resume}}" in texts and bool(re.search(r"\.(pdf|docx)$", item["value"])) \
        or any(_same(item["value"], t) for t in texts)


def unexplained(before: list[dict], after: list[dict], questions: list[dict], answers: list[dict]) -> list[str]:
    """What the form holds that is none of your answers and wasn't there before it was filled, for you to check.
    `before` and `after` are browser.read_values: {qid, label, value, ticked}. A control the question of which is known
    must hold that question's answer; any other must hold one of the answers."""
    had = {(i["label"], i["value"]) for i in before}
    labels = {q["id"]: q["label"] for q in questions}
    return [f"“{i['value']}” in “{i['label']}”" for i in after
            if i["value"].strip() and (i["label"], i["value"]) not in had and not _explained(i, labels, answers)]
