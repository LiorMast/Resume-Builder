"""Self-repair: an application that failed is diagnosed by Claude, and tried again with the fix it proposes.

The first tries add steps to the recipe, the last ones run it rewritten (fixes.py); Settings says how many of each.
Everything seen and tried is kept in a folder (report.py). Two rules hold whatever Claude says: what may have been sent
is never sent again, and an answer you haven't approved is shown to you first (the runner sees to that one).

An application you marked as failed yourself (`reported`) is diagnosed the same way, but its fix waits for Retry.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import replace
from pathlib import Path

from backend import store
from backend.apply import doctor, fixes, runner, sites, timing
from backend.apply.browser import BrowserBusy
from backend.apply.codecheck import Refused
from backend.apply.evidence import Evidence
from backend.apply.model import settings
from backend.apply.report import Report, last_run
from tools import llm

SENT = {"yes": "Claude thinks it was sent:", "no": "Claude thinks it was not sent:",
        "unknown": "Claude can't tell whether it was sent:"}
REPORTED = {"submitted": "The app saw it confirmed as sent, but the applicant says it failed:",
            "unsure": "The app saw no confirmation, and the applicant says it failed:"}
MAYBE_SENT = "Claude thinks it was sent after all: check with the company before you press Retry."


def claude():
    """The client for diagnoses: always Claude Code, whichever provider answers form questions."""
    return llm.make_client("claude")


class _Repair:
    def __init__(self, app: dict, ctx: runner.Context | None, failure: runner.Failure, client):
        self.id, self.ctx, self.failure, self.client = app["id"], ctx, failure, client
        self.approving = app["status"] == "submitting"
        limits = settings()
        self.tries, self.code_tries = limits["fix_tries"], limits["code_tries"]
        self.note = ""
        self.history = [{"kind": app["fix"]["kind"], "what": "The fix this application already ran with",
                         "fix": app["fix"], "result": "failed", "message": failure.message}] if app["fix"] else []
        self.report = Report(store.get_application(self.id), failure, ctx.folder if ctx else None)
        self.url, self.source = self.report.app["apply_url"], sites.source(self.report.recipe)
        if self.report.recipe.careful:  # only diagnosed: opening the site again and again would give the app away
            self.tries = self.code_tries = 0

    def run(self) -> None:
        done = 0
        # a hang, or nobody answering during a try: nothing to fix or diagnose
        while self.failure and not (self.failure.passing or self.failure.explained):
            kind = ""  # only a diagnosis: it can't be tried again, or no tries are wanted
            if self.failure.repairable and self.tries:
                if done == self.tries:
                    return
                done += 1
                kind = self.kind(done)
            reply = self.ask(kind, f"try {done} of {self.tries}")
            if reply is None or self.is_final(reply, kind):
                return
            self.attempt(kind, reply, f"{done} of {self.tries}")

    def prepare(self) -> None:
        """The diagnosis of an application you marked as failed, with a fix that waits for Retry."""
        kind, fix = self.kind(1) if self.tries else "", None
        if reply := self.consult(kind):
            self.report.diagnosed(reply)
            self.note = MAYBE_SENT if reply["sent"] == "yes" else reply["give_up"]
            if kind and not self.note:
                result, message = "ready", ""
                try:
                    fix = self.build(kind, reply)
                except Refused as e:
                    result, message = "refused", str(e)
                self.report.tried(kind, reply["what"], fix, result, message=message, code=reply.get("code", ""),
                                  original=self.source[1])
        self.report.finish("failed", self.note)
        if (store.get_application(self.id) or {}).get("status") == "failed":  # else you didn't wait for this
            store.update_application(self.id, diagnosis=self.report.summary(), fix=fix)

    def kind(self, number: int) -> str:
        """The kind of fix this try takes."""
        return "steps" if number <= self.tries - self.code_tries else "code"

    def ask(self, kind: str, which: str) -> dict | None:
        """Claude's reply on a run that just failed. While it thinks, an application that may have been sent stays
        "submitting": should the app stop now, it becomes unsure, never queued again."""
        needs = f"It failed: Claude is working out a fix ({which})." if kind else "It failed: Claude is looking into why."
        if self.failure.status == "failed":
            runner.still_wanted(self.id)
            store.update_application(self.id, status="preparing", needs=needs)
        else:
            store.update_application(self.id, status="submitting", needs=needs)
        if reply := self.consult(kind):
            runner.still_wanted(self.id)
            self.report.diagnosed(reply)
            self.keep()
        return reply

    def consult(self, kind: str) -> dict | None:
        """Claude's reply, or None (with a note) when there is none to be had."""
        case = doctor.Case(self.failure, self.report.job, self.url, self.source, self.history)
        try:
            with timing.step("Claude's diagnosis"):
                return doctor.ask(self.client or claude(), case, kind)
        except Exception as e:  # not installed, signed out, out of usage, no reply: the report is there without it
            self.note = f"Claude could not diagnose it: {e}"
            return None

    def is_final(self, reply: dict, kind: str) -> bool:
        """Whether this is where it ends: nothing to try, nothing that could work, or it may have been sent. A failed
        run that can't work, or that Claude thinks was sent, is explained: it isn't queued for another try either."""
        failure, view = self.failure, f"{SENT[reply['sent']]} {reply['cause']}"
        if failure.status == "unsure":
            failure.fields["needs"] = f"{failure.fields['needs']} {view}"
        elif failure.status == "review" and reply["sent"] != "no":
            self.note = view
            if reply["sent"] == "yes":  # its "error" was none: not something to send again
                self.failure = replace(failure, status="unsure", message=f"{failure.message} {view}",
                                       fields={"needs": f"{runner.NO_CONFIRMATION} {view}"})
            return True
        self.note = reply["give_up"]
        if failure.status == "failed" and (reply["give_up"] or reply["sent"] == "yes"):
            self.note = reply["give_up"] or view
            self.failure = replace(failure, explained=True, passing=False)
            return True
        return not kind or bool(reply["give_up"])

    def attempt(self, kind: str, reply: dict, which: str) -> None:
        """Run the application again with the fix. A fix that is refused counts as a try: Claude is told why."""
        code, what = reply.get("code", ""), reply["what"]
        told = {k: reply[k] for k in reply if k not in ("cause", "sent", "give_up", "permanent_fix", "what")}
        fix, result, message = None, "refused", ""
        try:
            fix = self.build(kind, reply)
        except Refused as e:
            message = str(e)
        else:
            store.add_event(self.id, "error", self.failure.message, self.failure.shot)
            store.add_event(self.id, "fix", f"Trying a fix ({which}): {what}")
            store.update_application(self.id, status="preparing", needs=f"Trying a fix ({which}): {what}")
            self.failure = runner.attempt(store.get_application(self.id), self.ctx, fix, approving=self.approving)
            result = self.result() if not self.failure or self.failure.status == "unsure" else "failed"
            message = self.failure.message if self.failure else ""
        self.history.append({"kind": kind, "what": what, "fix": told, "result": result, "message": message})
        self.report.tried(kind, what, fix, result, self.failure if result not in ("refused",) else None,
                          message=message, code=code, original=self.source[1])
        self.keep()

    def build(self, kind: str, reply: dict) -> dict:
        """The fix in the reply, checked, its code in the try's folder; Refused when it can't be used."""
        path = self.report.next_try() / "recipe.py"
        fix = fixes.build(kind, reply, url=self.url, original=self.source[1], path=path)
        if kind == "code":
            path.write_text(reply["code"], encoding="utf-8")
        fixes.repaired(self.report.recipe, fix, self.url)  # a rewritten recipe has to load
        return fix

    def result(self) -> str:
        return self.failure.status if self.failure else store.get_application(self.id)["status"]

    def keep(self) -> None:
        store.update_application(self.id, diagnosis=self.report.summary())

    def finish(self) -> None:
        self.report.finish(self.result(), self.note)
        self.keep()


def recover(app: dict, ctx: runner.Context, failure: runner.Failure, *, client=None) -> runner.Failure | None:
    """Try to get a failed application through: None when it got where it should, else the failure it ended with. A
    trouble of the repair's own (a full disk, say) never hides how the application's last run ended."""
    repair = None
    try:
        repair = _Repair(app, ctx, failure, client)
        try:
            repair.run()
        finally:
            repair.finish()
    except (runner.Stopped, BrowserBusy):
        raise
    except Exception as e:
        store.add_event(app["id"], "diagnosis", f"The self-repair stopped: {type(e).__name__}: {e}")
    return repair.failure if repair else failure


def _left_by_last_run(app: dict) -> tuple[Evidence, str]:
    """What the application's last run left: the evidence and error in its report, else its newest picture."""
    events, seen, error = store.list_events(app["id"]), Evidence(), ""
    folder = (app["diagnosis"] or {}).get("folder")
    began = max((dt.datetime.fromisoformat(e["at"]).timestamp() for e in events if e["kind"] == "opened"), default=0)
    if folder and (report := Path(folder, "report.json")).exists() and report.stat().st_mtime > began:
        seen, error = last_run(report.parent)  # else a later run went well, and left no report
    shots = [e["id"] for e in events if e["has_shot"]]
    if shots and not seen.form_shot:
        seen.form_shot = store.event_shot(app["id"], shots[-1])
    return seen, error


def reported(app: dict, details: str, *, client=None) -> None:
    """You marked `app` (as it was until then) as failed: diagnose it from what you say and what its last run left.
    Nothing is sent from here."""
    try:
        seen, error = _left_by_last_run(app)
        failure = runner.Failure("failed", f"{REPORTED[app['status']]} {details}", {}, trace=error, evidence=seen,
                                 questions=app["questions"], answers=app["answers"])
        with timing.run(app["id"], watched=False):  # a new run of it may be under way
            _Repair(app, None, failure, client).prepare()
    except Exception as e:  # a full disk, say: it is marked as failed all the same
        store.add_event(app["id"], "diagnosis", f"The diagnosis stopped: {type(e).__name__}: {e}")
