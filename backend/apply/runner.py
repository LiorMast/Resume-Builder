"""One application through its states: read the form, answer it, stop for you or submit, and handle challenges.

The browser is behind the Driver/Session protocols (Playwright in driver.py, a script in the tests). Status changes
go through store.update_application and store.add_event only.

`attempt` goes through the form once and returns what went wrong, if anything, without giving up on the application;
`run` hands that to the self-repair (Context.recover, see healing.py) and writes what is left of it.

A batch job is queued without a resume, so its run builds one. One that fails goes to the end of the queue for one
more try (`settle`).
"""
from __future__ import annotations

import copy
import datetime as dt
import traceback
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Protocol

from backend import resumes, store
from backend.apply import ai, bank, browser, sites, timing
from backend.apply.answers import CHOICES, normalize, resolve, unknown
from backend.apply.evidence import Evidence, OpenFailed, for_the_record
from backend.apply.files import resume_file
from backend.apply.fixes import unexplained
from backend.apply.locate import resolve_apply_url
from backend.apply.model import AGAIN, BY_HAND, IN_BATCH, settings
from humanbrowser import StartFailed

CHALLENGE_WAIT = 600   # seconds a person has to clear a challenge while watching
POLL = 2               # seconds between looks at a captcha or sign-in being cleared
GONE = "The job or its saved resume was deleted."
NO_LINK = "No link to apply at: add the application form link on the job."
NO_FORM = "No application form was found on the page: check the form link, or record a macro for this site."
UNTRUSTED = "This site has no approved submission yet"
FORM_ERROR = "The form shows an error after Submit: see the screenshot and the log."
NO_CONFIRMATION = "No confirmation came after Submit. Check whether it was sent."
SENT_EARLY = "The page says thank you before Submit: the fix may have sent it. Check whether it was sent."
CANNOT_TELL = ("The page stopped answering while a fix was at work, which may have sent it. Check whether it was "
               "sent.")
TIMED_OUT = "Nobody answered in 10 minutes."
ONE_MORE_TRY = "It failed: one more try once the rest of the batch is done."
SENT_BY_YOU = "You marked the job as sent while it waited, so the app did not send it."
DAILY_CAREFUL = 2      # applications a day on a site whose recipe is careful
TOO_MANY = (f"On this site the app works on at most {DAILY_CAREFUL} applications a day, so your account there doesn't look "
            "automated: try again tomorrow, or apply by hand.")
NEEDS_WINDOW = ("On this site the app only works in a window you can see, and none would open (is the desktop locked or "
                "disconnected?).")
ALWAYS_REVIEWED = "The app never sends on this site without your review"
CHECK_IS_YOURS = ("The site wants to check that it's you: sign in, type the code or solve the captcha in the browser "
                  "window. On this site the app leaves that to you.")
WENT_HIDDEN = "The browser window would not open (is the desktop locked or disconnected?): going on with it hidden."
NEEDS_YOU = {
    "captcha": "A captcha appeared: press I'm here and solve it in the browser window.",
    "code": "The site sent a verification code to your email: press I'm here and type it in.",
    "login": "The site asks you to sign in, and the browser has no password saved for it: use Sign in to a site and let "
             "Chrome save the password, then I'm here.",
}
SIGNED_IN = "Signed in with the password saved in the browser."
SIGN_IN_REFUSED = ("Signing in with the password saved in the browser didn't work: use Sign in to a site, then I'm "
                   "here.")
WAITING = {
    "captcha": "Solve the captcha in the browser window.",
    "code": "Type the verification code the site emailed you.",
    "login": "Sign in to the site in the browser window.",
}


class Session(Protocol):
    recipe_key: str
    errors: list[str]                   # what the form said was wrong, after a Submit that wasn't confirmed
    def questions(self) -> list[dict]: ...
    def fill(self, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None: ...  # an answer the
    # form has no option for may be changed to the nearest one it has, as a new one for you to check
    def next_page(self) -> bool: ...    # press the form's Next: False when this was the last page
    def screenshot(self) -> bytes: ...
    def submit(self) -> str: ...        # "confirmed" | "error" | "" (no confirmation seen)
    def outcome(self) -> str: ...       # the same, looked at again (after a code or a captcha)
    def challenge(self) -> str: ...     # WAITING value
    def solve_captcha(self) -> str: ...  # clear the captcha (its box, its puzzle): what did it, or ""
    def sign_in(self) -> str: ...       # with the password saved in the browser: "signed in" | "refused" | "" (none)
    def enter_code(self, code: str) -> None: ...
    def evidence(self) -> Evidence: ...  # what the page shows and said, for a report on a failure
    def values(self) -> list[dict]: ...  # what the form holds now (browser.read_values)
    def already_sent(self) -> bool: ...  # the page thanks you for applying (asked before Submit, when a fix is in use)
    def close(self) -> None: ...


class Driver(Protocol):
    no_window: bool                     # a window is known not to open now (the desktop is locked)
    def open(self, recipe_key: str, url: str, *, headed: bool, fix: dict | None = None) -> Session: ...


@dataclass
class Failure:
    """A run that didn't get through: what the application becomes unless it is repaired, and what is known about it."""
    status: str                       # "failed" | "review" (the form refused it) | "unsure" (it may have been sent)
    message: str                      # what happened, for the log
    fields: dict                      # what is written with the status: its error, or what it needs from you
    repairable: bool = False          # the page opened and nothing was sent: it can be tried again with a fix
    explained: bool = False           # the message says it all (no link, nobody answered): nothing to diagnose
    passing: bool = False             # it may go better later, though there is nothing to diagnose
    trace: str = ""
    shot: bytes | None = None
    evidence: Evidence | None = None
    questions: list[dict] = field(default_factory=list)  # as far as the run got
    answers: list[dict] = field(default_factory=list)


@dataclass
class Context:
    driver: Driver
    client: Callable[[], object | None]                   # the AI client, or None when not set up
    wait: Callable[[int, str, float], str | None]         # (app_id, what, seconds) -> "code:<digits>" | "cancel" | None
    folder: Path                                          # scratch folder for the rendered file
    recover: Callable[[dict, Context, Failure], Failure | None] | None = None  # self-repair: what is left of a failure


class _Ended(Exception):
    """The application reached a state where this run stops (its status is already written)."""


class _Failed(Exception):
    def __init__(self, failure: Failure):
        super().__init__(failure.message)
        self.failure = failure


class Stopped(Exception):
    """You took the application out of the run's hands, in the app."""


class _Cancelled(Stopped):
    pass


class _Superseded(Stopped):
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


def _picture(session: Session | None) -> bytes | None:
    """What the page shows, None when it can't say, a hang included: a picture never gets in the way of what is being
    written."""
    try:
        return for_the_record(session.screenshot) if session is not None else None
    except timing.Hung:
        return None


def still_wanted(app_id: int) -> None:
    """Stop if the application was cancelled, or put back in the queue, in the app while its run was busy."""
    status = (store.get_application(app_id) or {}).get("status")
    if status == "cancelled":
        raise _Cancelled
    if status not in ("preparing", "submitting"):
        raise _Superseded


class _Run:
    def __init__(self, app: dict, ctx: Context, fix: dict | None = None):
        self.app, self.ctx, self.id = app, ctx, app["id"]
        self.fix = copy.deepcopy(fix)
        self.session: Session | None = None
        self.asked: list[dict] = []    # the questions read and the answers given so far
        self.given: list[dict] = []
        self.tried_sign_in = False
        self.clicked = False   # Submit was clicked: from here on nothing may be sent again on its own
        self.fix_filled = False   # a fix started filling the form, which may send it on the way
        self.job = self.version = self.recipe = None
        self.profile = store.data().profile or {}
        self.fields = bank.load()

    # ---- ends
    def end(self, status: str, kind: str, message: str, **fields) -> None:
        """Stop here with the application where it should be; the fix it ran with, if any, stays with it."""
        store.update_application(self.id, status=status, fix=self.fix, **fields)
        timing.log.info("now %s", status)
        store.add_event(self.id, kind, message, _picture(self.session))
        raise _Ended

    def failure(self, status: str, message: str, *, explained: bool = False, passing: bool = False, trace: str = "",
                evidence=None, **fields) -> Failure:
        opened = self.session is not None or evidence is not None
        if evidence is None and self.session is not None and not explained:
            try:
                evidence = for_the_record(self.session.evidence)
            except timing.Hung as e:  # it hung before this: Playwright's own limit ended the call that found out
                explained = passing = True
                message = f"{e} {message}"
                if "error" in fields:
                    fields["error"] = f"{e} {fields['error']}"
        return Failure(status, message, fields, repairable=opened and status != "unsure" and not explained,
                       explained=explained, passing=passing, trace=trace, evidence=evidence,
                       shot=evidence.form_shot if evidence else _picture(self.session), questions=self.asked,
                       answers=self.given)

    def fail(self, status: str, message: str, **more) -> None:
        raise _Failed(self.failure(status, message, **more))

    def broke(self, e: Exception) -> Failure:
        """What anything the page or the code throws (or nobody answering) makes of the application."""
        error, trace = str(e) or type(e).__name__, "".join(traceback.format_exception(e))
        hung = isinstance(e, timing.Hung)  # its Chrome was stopped: nothing to diagnose, and it may go better later
        explained = hung or isinstance(e, (_TimedOut, browser.DeadEnd))
        if isinstance(e, browser.AlreadySent) and not self.app["dry_run"]:  # you can mark it as sent
            return self.failure("unsure", error, error=error, needs=error, explained=True)
        if isinstance(e, _TimedOut):
            error = TIMED_OUT
        if self.clicked and not isinstance(e, browser.NotSent):  # it may have been sent: never failed (Retry resends)
            return self.failure("unsure", f"{NO_CONFIRMATION} {error}", error=error, needs=NO_CONFIRMATION,
                                explained=explained, trace=trace)
        return self.failure("failed", error, error=error, needs="", explained=explained, passing=hung, trace=trace,
                            evidence=e.evidence if isinstance(e, OpenFailed) else None)

    # ---- steps
    def build_resume(self) -> int:
        """Make and keep the job's resume: at once, so that another attempt finds it rather than making a second."""
        with timing.step("resume"):
            version_id = resumes.build(self.job, self.ctx.client())["id"]
        store.update_application(self.id, version_id=version_id)
        store.add_event(self.id, "resume", "Built the resume.")
        return version_id

    def start(self, approving: bool) -> None:
        self.job = store.get_job(self.app["job_id"])
        # a batch waits for hours, and you may have applied meanwhile; what you ask for yourself still runs
        if self.job and self.job["sent_at"] and self.app["batch"] and self.app["turn"] != BY_HAND:
            self.end("cancelled", "cancelled", SENT_BY_YOU, needs="")
        version_id = self.app["version_id"]
        # a batch job is queued without one; what you approved is never swapped for a resume you haven't seen
        if self.job and not version_id and self.app["batch"] and not approving:
            version_id = self.build_resume()
        self.version = store.get_version(version_id) if version_id else None
        if self.job is None or self.version is None:
            self.fail("failed", GONE, error=GONE, explained=True)
        url = self.app["apply_url"] or resolve_apply_url(self.job, store.load_feed())
        if not url:
            self.fail("failed", NO_LINK, error=NO_LINK, explained=True)
        self.recipes = sites.load()
        self.recipe = sites.pick_recipe(url, self.recipes["recorded"], forced=self.app["recipe"])
        store.update_application(self.id, recipe=self.recipe.key, apply_url=url)
        careful = self.recipe.careful
        headed = browser.has_display() and bool(
            careful or self.app["attended"] or (settings()["show_browser"] and not self.ctx.driver.no_window))
        if careful and not headed:
            self.fail("failed", NEEDS_WINDOW, error=NEEDS_WINDOW, explained=True)
        if careful and store.opened_today(self.recipe.key, besides=self.id) >= DAILY_CAREFUL:
            self.fail("failed", TOO_MANY, error=TOO_MANY, explained=True)
        store.add_event(self.id, "opened", f"{self.recipe.name or self.recipe.key}: {url}")
        try:
            self.session = self.ctx.driver.open(self.recipe.key, url, headed=headed, fix=self.fix)
        except StartFailed:
            if careful:
                self.fail("failed", NEEDS_WINDOW, error=NEEDS_WINDOW, explained=True)
            if not headed or self.app["attended"]:  # you are watching: the window is the point
                raise
            store.add_event(self.id, "opened", WENT_HIDDEN)
            self.session = self.ctx.driver.open(self.recipe.key, url, headed=False, fix=self.fix)
        with timing.step("load page"):
            kind = self.session.challenge()
        if kind:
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
            self.fail("failed", NO_FORM, error=NO_FORM)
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
            needs.append(ALWAYS_REVIEWED if self.recipe.careful else UNTRUSTED)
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
            if self.change(got):
                needs = self.needs(answers + got, [*notes, needs])
            questions, answers = questions + asked, answers + got
            self.asked, self.given = questions, answers
            if odd := self.fill(asked, got):
                needs = " ".join([*filter(None, [needs]), f"The fix filled in {', '.join(odd)}: check it."])
            if not needs and unknown(got):  # the form took a near match in place of an answer
                needs = self.needs(answers, notes)
            if needs:
                self.stop(questions, answers, needs)
            if not self.next_page():
                break
            page += 1
        trusted = sites.is_trusted(self.recipe.key, self.recipes)
        if (unseen or not approving) and (self.app["dry_run"] or self.app["mode"] == "review" or not trusted):
            self.stop(questions, answers, self.needs(answers, notes))
        self.send(questions, answers)

    def change(self, answers: list[dict]) -> bool:
        """Put the fix's answers in place of these, as new ones for you to check. True when it changed any."""
        values = {a["qid"]: a["value"] for a in (self.fix or {}).get("answers", [])}
        changed = [a for a in answers if a["qid"] in values and a["value"] != values[a["qid"]]]
        for a in changed:
            a.update(value=values[a["qid"]], source="ai_option", known=False, save="")
        return bool(changed)

    def fill(self, questions: list[dict], answers: list[dict]) -> list[str]:
        """Fill the page. With a fix in use, returns what it put on the form that is none of the answers."""
        still_wanted(self.id)
        by_id = {q["id"]: q for q in questions}
        files = {}
        upload = next((a for a in answers if a["value"] == "{{resume}}"), None)
        if upload is not None:
            accept = by_id.get(upload["qid"], {}).get("accept", "")
            with timing.step("resume file"):
                files["{{resume}}"] = resume_file(self.version, self.job, accept, self.ctx.folder)
        if not self.fix:
            with timing.step("fill"):
                self.session.fill(questions, answers, files)
            return []
        with timing.step("fill"):
            before = self.session.values()
        still_wanted(self.id)
        # the fix may send the form from here on: cut off, this run must be found unsure, never queued or failed
        store.update_application(self.id, status="submitting")
        self.fix_filled = True
        with timing.step("fill"):
            self.session.fill(questions, answers, files)
        self.check_not_sent("fill")
        with timing.step("fill"):
            after = self.session.values()
        seen = self.fix.get("seen", [])
        odd = [o for o in unexplained(before, after, questions, answers) if o not in seen]
        if odd:  # you are shown them now: they don't stop the next run
            self.fix["seen"] = seen + odd
        return odd

    def next_page(self) -> bool:
        with timing.step("next page"):
            went = self.session.next_page()
        self.check_not_sent("next page")
        return went

    def check_not_sent(self, step: str) -> None:
        """Only Submit may send. A fix that sent the form on its way there, or may have (its page can't be asked),
        leaves it for you to check. `step`: the one the fix was at."""
        if not self.fix:
            return
        try:
            with timing.step(step):
                sent = self.session.already_sent()
        except Exception as e:  # whatever went wrong: not knowing means it may have been sent
            hung = isinstance(e, timing.Hung)
            self.fail("unsure", CANNOT_TELL, needs=CANNOT_TELL, explained=hung, passing=hung,
                      trace="".join(traceback.format_exception(e)))
        if sent:
            self.fail("unsure", SENT_EARLY, needs=SENT_EARLY)

    def after_a_break(self, failure: Failure) -> Failure:
        """What a run that broke before Submit comes to. Once a fix has started filling, the page is asked once more
        whether it was sent: a fix that sent the form, its reply still on the way, looked like nothing before."""
        if not self.fix_filled or failure.status != "failed":  # `failed` after `clicked`: Submit was not found
            return failure
        try:
            self.check_not_sent("fill")
        except _Failed as e:
            found = e.failure
            return replace(failure, status="unsure", message=found.message, fields={**failure.fields, **found.fields},
                           repairable=False, explained=failure.explained or found.explained,
                           passing=failure.passing or found.passing, trace=failure.trace + found.trace)
        return failure

    def stop(self, questions: list[dict], answers: list[dict], needs: str) -> None:
        """End with the form filled but not sent, waiting for you (or end a dry run)."""
        status = "filled" if self.app["dry_run"] else "review"
        if self.fix:  # you are shown the answers it changed: from here on, what you approve counts
            shown = {a["qid"] for a in answers}
            self.fix["answers"] = [a for a in self.fix["answers"] if a["qid"] not in shown]
        self.end(status, "filled", needs or "Filled, not sent.", questions=questions, answers=answers, needs=needs)

    def send(self, questions: list[dict], answers: list[dict]) -> None:
        still_wanted(self.id)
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
                if not self.fix:  # a repaired run says nothing for the recipe on its own
                    sites.trust(self.recipe.key)
                self.end("submitted", "submitted", "Sent.", submitted_at=now, needs="")
            said = f" The form says: {'; '.join(self.session.errors)}" if self.session.errors else ""
            if result == "error":
                self.fail("review", FORM_ERROR + said, needs=FORM_ERROR)
            with timing.step("submit"):
                kind = self.session.challenge()
            if not kind or kind == "login":  # after Submit, a password box is more often "make an account" than a gate
                self.fail("unsure", NO_CONFIRMATION + said, needs=NO_CONFIRMATION)
            self.clear(kind)
            with timing.step("submit"):
                result = self.session.outcome()

    def clear(self, kind: str) -> None:
        """Clear a challenge: the app tries first (a captcha's box clicked, its picture puzzle solved; a sign-in with the
        password saved in the browser). If that isn't enough, a person clears it (unattended runs stop for them;
        attended ones wait up to 10 minutes)."""
        if self.recipe.careful:
            return self.leave_to_you()
        needs = NEEDS_YOU[kind]
        cleared, left = "", kind  # what cleared it, and what the page asks for after that
        if kind == "captcha":
            with timing.step("captcha"):
                cleared = self.session.solve_captcha()
                left = self.session.challenge() if cleared else kind
        if kind == "login" and not self.tried_sign_in:  # once a run: wrong passwords can lock the account
            self.tried_sign_in = True
            with timing.step("sign in"):
                result = self.session.sign_in()
                if result == "signed in":
                    cleared, left = SIGNED_IN, self.session.challenge()
            needs = SIGN_IN_REFUSED if result == "refused" else needs
        if cleared and left != kind:
            store.add_event(self.id, "challenge", cleared)
            if left and not self.clicked:  # a captcha after signing in, say (after Submit, after_submit looks again)
                self.clear(left)
            return
        if not self.app["attended"]:
            self.end("needs_you", "challenge", needs, waiting_for=kind, needs=needs)
        store.update_application(self.id, waiting_for=kind, needs=WAITING[kind])
        store.add_event(self.id, "challenge", WAITING[kind], _picture(self.session))
        try:
            if kind == "code":
                with timing.step("waiting for you", kind):
                    reply = self.ctx.wait(self.id, "code", CHALLENGE_WAIT)
                if reply == "cancel":
                    raise _Cancelled
                if not (reply or "").startswith("code:"):
                    raise _TimedOut
                with timing.step("sign in"):
                    self.session.enter_code(reply.removeprefix("code:"))
                return
            if not self.cleared_by_you(kind):
                raise _TimedOut
        finally:
            store.update_application(self.id, waiting_for="", needs="")

    def cleared_by_you(self, kind: str) -> bool:
        """Watch the window until you cleared what it asks for; False when nobody did in 10 minutes."""
        with timing.step("waiting for you", kind):
            for _ in range(CHALLENGE_WAIT // POLL):
                if self.ctx.wait(self.id, kind, POLL) == "cancel":
                    raise _Cancelled
                if not self.session.challenge():
                    return True
        return False

    def leave_to_you(self) -> None:
        """A careful site's check: the app never touches it. The window waits for you, watched or not, since opening the
        site once more for you would look worse."""
        store.update_application(self.id, waiting_for="login", needs=CHECK_IS_YOURS)
        store.add_event(self.id, "challenge", CHECK_IS_YOURS, _picture(self.session))
        try:
            if self.cleared_by_you("login"):
                return
        finally:
            store.update_application(self.id, waiting_for="", needs="")
        if self.clicked or self.app["attended"]:
            raise _TimedOut
        self.end("needs_you", "challenge", CHECK_IS_YOURS, waiting_for="login", needs=CHECK_IS_YOURS)


def attempt(app: dict, ctx: Context, fix: dict | None = None, *, approving: bool) -> Failure | None:
    """Go through the form once, repaired by `fix` when given: None when the application got where it should (its
    status is written), else what went wrong (nothing is written yet)."""
    work = _Run(app, ctx, fix)
    try:
        work.start(approving)
        work.walk(approving)
    except _Ended:
        pass
    except _Failed as e:
        return work.after_a_break(e.failure)
    except (Stopped, browser.BrowserBusy):
        raise
    except Exception as e:  # anything the page or the code throws
        return work.after_a_break(work.broke(e))
    finally:
        if work.session is not None:
            work.session.close()
    return None


def _one_more_try(app: dict, failure: Failure) -> bool:
    """Whether a failed application goes back in the queue: one of a batch on its first try (never what may have been
    sent), where another try could go better. A careful site is not opened again on the app's own say."""
    if failure.status != "failed" or (failure.explained and not failure.passing):
        return False
    now = store.get_application(app["id"])  # read again: the run set its recipe, and Stop may have changed its turn
    return now["turn"] == IN_BATCH and not sites.is_careful(now["recipe"])


def settle(app: dict, failure: Failure) -> None:
    """Write what became of an application (as it was claimed) that didn't get through; a fix it ran with didn't help,
    so it goes. A failure never overrides a cancel or a Retry made meanwhile; what may have been sent is always
    written, so that it can't be hidden."""
    status, fields = failure.status, failure.fields
    if status == "failed":
        still_wanted(app["id"])
    if _one_more_try(app, failure):
        status = "approved" if app["status"] == "submitting" else "queued"
        fields = {**fields, "turn": AGAIN, "needs": ONE_MORE_TRY}
    store.update_application(app["id"], status=status, waiting_for="", fix=None, **fields)
    timing.log.info("now %s", status)
    kind = "error" if failure.status == "review" else failure.status
    store.add_event(app["id"], kind, failure.message, failure.shot)


def run(app: dict, ctx: Context) -> None:
    """Take a claimed application (status preparing or submitting) as far as it can go. A busy browser raises
    BrowserBusy: the worker puts the application back, still attended if it was, and tries again later."""
    try:
        with timing.run(app["id"]):
            store.update_application(app["id"], needs="", error="")  # what an earlier try left
            failure = attempt(app, ctx, app["fix"], approving=app["status"] == "submitting")
            tried = app["turn"] == AGAIN and (app["diagnosis"] or {}).get("tries")  # fixes didn't help the first time
            if failure and ctx.recover and not failure.explained and not tried:
                failure = ctx.recover(app, ctx, failure)
            if failure:
                settle(app, failure)
    except _Superseded:
        return
    except _Cancelled:
        store.update_application(app["id"], status="cancelled", waiting_for="", needs="")
        store.add_event(app["id"], "cancelled", "Cancelled.")
    store.update_application(app["id"], attended=False)
