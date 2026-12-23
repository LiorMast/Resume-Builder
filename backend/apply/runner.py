"""One application through its states: read the form, answer it, stop for you or submit, and handle challenges.

The browser is behind the Driver/Session protocols (Playwright in driver.py, a script in the tests). Status changes
go through store.update_application and store.add_event only.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from backend import store
from backend.apply import ai, bank, browser, sites, timing
from backend.apply.answers import CHOICES, normalize, resolve, unknown
from backend.apply.files import resume_file
from backend.apply.locate import resolve_apply_url
from backend.apply.model import settings
from humanbrowser import StartFailed

CHALLENGE_WAIT = 600   # seconds a person has to clear a challenge while watching
POLL = 2               # seconds between looks at a captcha or sign-in being cleared
GONE = "The job or its saved resume was deleted."
NO_LINK = "No link to apply at: add the application form link on the job."
NO_FORM = "No application form was found on the page: check the form link, or record a macro for this site."
UNTRUSTED = "This site has no approved submission yet"
FORM_ERROR = "The form shows an error after Submit: see the screenshot and the log."
NO_CONFIRMATION = "No confirmation came after Submit. Check whether it was sent."
TIMED_OUT = "Nobody answered in 10 minutes."
WENT_HIDDEN = "The browser window would not open (is the desktop locked or disconnected?): going on with it hidden."
NEEDS_YOU = {
    "captcha": "A captcha appeared: press I'm here and solve it in the browser window.",
    "code": "The site sent a verification code to your email: press I'm here and type it in.",
    "login": "The site asks you to sign in: use Sign in to a site, then I'm here.",
}
WAITING = {
    "captcha": "Solve the captcha in the browser window.",
    "code": "Type the verification code the site emailed you.",
    "login": "Sign in to the site in the browser window.",
}


class Session(Protocol):
    recipe_key: str
    errors: list[str]                   # what the form said was wrong, after a Submit that wasn't confirmed
    def questions(self) -> list[dict]: ...
    def fill(self, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None: ...
    def next_page(self) -> bool: ...    # press the form's Next: False when this was the last page
    def screenshot(self) -> bytes: ...
    def submit(self) -> str: ...        # "confirmed" | "error" | "" (no confirmation seen)
    def outcome(self) -> str: ...       # the same, looked at again (after a code or a captcha)
    def challenge(self) -> str: ...     # WAITING value
    def solve_captcha(self) -> str: ...  # clear the captcha (its box, its puzzle): what did it, or ""
    def enter_code(self, code: str) -> None: ...
    def close(self) -> None: ...


class Driver(Protocol):
    no_window: bool                     # a window is known not to open now (the desktop is locked)
    def open(self, recipe_key: str, url: str, *, headed: bool) -> Session: ...


@dataclass
class Context:
    driver: Driver
    client: Callable[[], object | None]                   # the AI client, or None when not set up
    wait: Callable[[int, str, float], str | None]         # (app_id, what, seconds) -> "code:<digits>" | "cancel" | None
    folder: Path                                          # scratch folder for the rendered file


class _Ended(Exception):
    """The application reached a state where this run stops (its status is already written)."""


class _Cancelled(Exception):
    pass


class _Superseded(Exception):
    """The application was put back in the queue (tried again, or I'm here) while this run was still busy: the
    next run owns it, so this one stops without writing anything."""


class _TimedOut(Exception):
    pass


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _still_fits(answer: dict, before: dict | None, now: dict) -> bool:
    """An approved answer still applies to the question as the form asks it now: the same kind of control and, for a
    choice, options that still include the approved one. One left blank fits while the question is optional."""
    if before is not None and before.get("kind") != now.get("kind"):
        return False
    if answer["value"] in ("", []):
        return not now.get("required")
    options = {normalize(o) for o in now.get("options") or []}
    if now.get("kind") not in CHOICES or not options:
        return True
    values = answer["value"] if isinstance(answer["value"], list) else [answer["value"]]
    return all(normalize(v) in options for v in values)


def _page_of(qid: str) -> int:
    """The form page a question is on: ids on page 2 onwards start "p<n>:"."""
    head, sep, _ = qid.partition(":")
    return int(head[1:]) if sep and head[:1] == "p" and head[1:].isdigit() else 1


def _shot(app_id: int, session: Session | None, kind: str, message: str) -> None:
    shot = None
    if session is not None:
        try:
            shot = session.screenshot()
        except Exception:  # a screenshot is a nice-to-have; the event still records what happened
            shot = None
    store.add_event(app_id, kind, message, shot)


def _end(app_id: int, session: Session | None, status: str, kind: str, message: str, **fields) -> None:
    store.update_application(app_id, status=status, **fields)
    timing.log.info("now %s", status)
    _shot(app_id, session, kind, message)
    raise _Ended


class _Run:
    def __init__(self, app: dict, ctx: Context):
        self.app, self.ctx, self.id = app, ctx, app["id"]
        self.session: Session | None = None
        self.clicked = False   # Submit was clicked: from here on nothing may be sent again on its own
        self.job = self.version = self.recipe = None
        self.profile = store.data().profile or {}
        self.fields = bank.load()

    # ---- steps
    def start(self) -> None:
        self.job = store.get_job(self.app["job_id"])
        self.version = store.get_version(self.app["version_id"]) if self.app["version_id"] else None
        if self.job is None or self.version is None:
            _end(self.id, None, "failed", "failed", GONE, error=GONE)
        url = self.app["apply_url"] or resolve_apply_url(self.job, store.load_feed())
        if not url:
            _end(self.id, None, "failed", "failed", NO_LINK, error=NO_LINK)
        self.recipes = sites.load()
        self.recipe = sites.pick_recipe(url, self.recipes["recorded"], forced=self.app["recipe"])
        store.update_application(self.id, recipe=self.recipe.key, apply_url=url)
        headed = browser.has_display() and bool(
            self.app["attended"] or (settings()["show_browser"] and not self.ctx.driver.no_window))
        store.add_event(self.id, "opened", f"{self.recipe.name or self.recipe.key}: {url}")
        try:
            self.session = self.ctx.driver.open(self.recipe.key, url, headed=headed)
        except StartFailed:
            if not headed or self.app["attended"]:  # you are watching: the window is the point
                raise
            store.add_event(self.id, "opened", WENT_HIDDEN)
            self.session = self.ctx.driver.open(self.recipe.key, url, headed=False)
        if kind := self.session.challenge():
            self.clear(kind)

    def approved(self, questions: list[dict]) -> dict[str, dict]:
        """The answers you approved earlier, by question, for the questions the form still asks the same way."""
        before = {q["id"]: q for q in self.app["questions"]}
        given = {a["qid"]: a for a in self.app["answers"] if a.get("known")}
        return {q["id"]: given[q["id"]] for q in questions
                if q["id"] in given and _still_fits(given[q["id"]], before.get(q["id"]), q)}

    def answers(self, questions: list[dict]) -> tuple[list[dict], str]:
        """Fresh answers, with ones you approved earlier in their place, completed by the AI where it can help."""
        fresh = resolve(questions, self.fields, self.profile)
        earlier = self.approved(questions)
        merged = [earlier.get(a["qid"], a) for a in fresh]
        return ai.complete(self.ctx.client(), questions, merged, self.fields, self.profile, self.job)

    def questions(self, page: int) -> list[dict]:
        """The questions on the form's page showing. Ids on page 2 onwards carry "p<n>:", so an answer you approved
        can't land on another page's field."""
        with timing.step("read questions"):
            questions = self.session.questions()
        if not questions and page == 1 and self.recipe.reads_form:
            _end(self.id, self.session, "failed", "failed", NO_FORM, error=NO_FORM)
        return questions if page == 1 else [dict(q, id=f"p{page}:{q['id']}") for q in questions]

    def needs(self, answers: list[dict], notes: list[str]) -> str:
        """What there is for you to do before this is sent: answers to check, missing answers, an untrusted site."""
        new = unknown(answers)
        missing = sum(a["source"] == "missing" for a in new)
        needs = []
        if len(new) > missing:
            needs.append(_plural(len(new) - missing, "new answer to check", "new answers to check"))
        if missing:
            needs.append(_plural(missing, "required question has no answer", "required questions have no answer"))
        if not sites.is_trusted(self.recipe.key, self.recipes):
            needs.append(UNTRUSTED)
        needs += [note.rstrip(".") for note in notes if note]
        return ". ".join(needs) + "." if needs else ""

    def recheck(self, questions: list[dict]) -> tuple[list[dict], str]:
        """The answers you approved, for a page you have seen; fresh ones, and what changed, when the page now asks
        something new or asks it differently."""
        approved = self.approved(questions)
        given = {a["qid"] for a in self.app["answers"] if a.get("known")}
        fresh = resolve(questions, self.fields, self.profile)
        new = [q for q, a in zip(questions, fresh) if q["id"] not in given and (q.get("required") or unknown([a]))]
        changed = [q for q in questions if q["id"] in given and q["id"] not in approved]
        if not (new or changed):
            return [approved.get(a["qid"], a) for a in fresh], ""
        answers, ai_message = self.answers(questions)
        what = [_plural(len(new), "new question", "new questions")] if new else []
        if changed:
            what.append(_plural(len(changed), "changed question", "changed questions"))
        return answers, f"The form changed since you approved it: {' and '.join(what)}. {ai_message}".strip()

    def walk(self, approving: bool) -> None:
        """Go through the form page by page: answer each page, fill it, and go on with Next. Stop for you on a page
        with answers to check. After the last page, stop for a dry run, Review mode or an untrusted site, unless you
        approved every page already; otherwise send."""
        seen = max((_page_of(q["id"]) for q in self.app["questions"]), default=1) if approving else 0
        questions, answers, notes, unseen, page = [], [], [], False, 1
        while True:
            asked = self.questions(page)
            if page <= seen:
                got, needs = self.recheck(asked)
            else:
                got, note = self.answers(asked)
                notes.append(note)
                needs = self.needs(answers + got, notes) if unknown(got) else ""
                unseen = unseen or bool(asked)
            questions, answers = questions + asked, answers + got
            self.fill(asked, got)
            if needs:
                self.stop(questions, answers, needs)
            with timing.step("next page"):
                more = self.session.next_page()
            if not more:
                break
            page += 1
        trusted = sites.is_trusted(self.recipe.key, self.recipes)
        if (unseen or not approving) and (self.app["dry_run"] or self.app["mode"] == "review" or not trusted):
            self.stop(questions, answers, self.needs(answers, notes))
        self.send(questions, answers)

    def still_wanted(self) -> None:
        """Stop if the application was cancelled, or put back in the queue, in the app while this run was busy."""
        status = (store.get_application(self.id) or {}).get("status")
        if status == "cancelled":
            raise _Cancelled
        if status not in ("preparing", "submitting"):
            raise _Superseded

    def fill(self, questions: list[dict], answers: list[dict]) -> None:
        self.still_wanted()
        by_id = {q["id"]: q for q in questions}
        files = {}
        upload = next((a for a in answers if a["value"] == "{{resume}}"), None)
        if upload is not None:
            accept = by_id.get(upload["qid"], {}).get("accept", "")
            with timing.step("resume file"):
                files["{{resume}}"] = resume_file(self.version, self.job, accept, self.ctx.folder)
        with timing.step("fill"):
            self.session.fill(questions, answers, files)

    def stop(self, questions: list[dict], answers: list[dict], needs: str) -> None:
        """End with the form filled but not sent, waiting for you (or end a dry run)."""
        status = "filled" if self.app["dry_run"] else "review"
        _end(self.id, self.session, status, "filled", needs or "Filled, not sent.", questions=questions,
             answers=answers, needs=needs)

    def send(self, questions: list[dict], answers: list[dict]) -> None:
        self.still_wanted()
        store.update_application(self.id, status="submitting", questions=questions, answers=answers, needs="")
        self.clicked = True
        with timing.step("submit"):
            result = self.session.submit()
        self.after_submit(result)

    def after_submit(self, result: str) -> None:
        while True:
            if result == "confirmed":
                now = dt.datetime.now(dt.UTC)
                store.update_job(self.job["id"], sent_version_id=self.version["id"], sent_at=now)
                sites.trust(self.recipe.key)
                _end(self.id, self.session, "submitted", "submitted", "Sent.", submitted_at=now, needs="")
            said = f" The form says: {'; '.join(self.session.errors)}" if self.session.errors else ""
            if result == "error":
                _end(self.id, self.session, "review", "error", FORM_ERROR + said, needs=FORM_ERROR)
            kind = self.session.challenge()
            if not kind or kind == "login":  # after Submit, a password box is more often "make an account" than a gate
                _end(self.id, self.session, "unsure", "unsure", NO_CONFIRMATION + said, needs=NO_CONFIRMATION)
            self.clear(kind)
            with timing.step("submit"):
                result = self.session.outcome()

    def clear(self, kind: str) -> None:
        """Clear a challenge: a captcha is cleared by the app first (its box clicked, its picture puzzle solved); if
        that isn't enough, a person clears it (unattended runs stop for them; attended ones wait up to 10 minutes)."""
        if kind == "captcha":
            with timing.step("captcha"):
                cleared = self.session.solve_captcha()
            if cleared and not self.session.challenge():
                store.add_event(self.id, "challenge", cleared)
                return
        if not self.app["attended"]:
            _end(self.id, self.session, "needs_you", "challenge", NEEDS_YOU[kind], waiting_for=kind,
                 needs=NEEDS_YOU[kind])
        store.update_application(self.id, waiting_for=kind, needs=WAITING[kind])
        _shot(self.id, self.session, "challenge", WAITING[kind])
        try:
            if kind == "code":
                with timing.step("waiting for you", kind):
                    reply = self.ctx.wait(self.id, "code", CHALLENGE_WAIT)
                if reply == "cancel":
                    raise _Cancelled
                if not (reply or "").startswith("code:"):
                    raise _TimedOut
                self.session.enter_code(reply.removeprefix("code:"))
                return
            with timing.step("waiting for you", kind):
                for _ in range(CHALLENGE_WAIT // POLL):
                    if self.ctx.wait(self.id, kind, POLL) == "cancel":
                        raise _Cancelled
                    if not self.session.challenge():
                        return
                raise _TimedOut
        finally:
            store.update_application(self.id, waiting_for="", needs="")


def run(app: dict, ctx: Context) -> None:
    """Take a claimed application (status preparing or submitting) as far as it can go."""
    work = _Run(app, ctx)
    superseded = False
    try:
        with timing.run(app["id"]):
            work.start()
            work.walk(approving=app["status"] == "submitting")
    except _Ended:
        pass
    except _Superseded:
        superseded = True
    except _Cancelled:
        store.update_application(app["id"], status="cancelled", waiting_for="", needs="")
        store.add_event(app["id"], "cancelled", "Cancelled.")
    except browser.BrowserBusy:  # the worker puts the application back and stops
        raise
    except Exception as e:  # anything the page or the code throws (or nobody answering): record it
        error = TIMED_OUT if isinstance(e, _TimedOut) else str(e) or type(e).__name__
        if work.clicked and not isinstance(e, browser.NotSent):  # it may have been sent: never failed (Retry resends)
            store.update_application(app["id"], status="unsure", error=error, waiting_for="", needs=NO_CONFIRMATION)
            _shot(app["id"], work.session, "unsure", f"{NO_CONFIRMATION} {error}")
        else:
            store.update_application(app["id"], status="failed", error=error, waiting_for="", needs="")
            _shot(app["id"], work.session, "failed", error)
    finally:
        if work.session is not None:
            work.session.close()
        if not superseded:
            store.update_application(app["id"], attended=False)
