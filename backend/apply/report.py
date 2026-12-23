"""The folder a failed application leaves behind: what failed, with everything seen, and each repair that was tried.

It is written as things happen, so a crash still leaves a usable report. It holds personal data (what was filled in,
screenshots, the CV), so it lives outside the repository, readable only by you.
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import os
import shutil
import subprocess
from pathlib import Path

from backend import store
from backend.apply import sites
from backend.apply.evidence import Evidence
from backend.apply.model import settings

ROOT = Path(__file__).resolve().parents[2]
RESULTS = {  # how it ended, for report.md
    "submitted": "submitted: the application was sent.", "filled": "filled: the dry run got through.",
    "review": "review: the form is filled and waits for your review before it is sent.",
    "needs_you": "needs you: it got further, and waits for you (a captcha, a code or a sign-in).",
    "unsure": "unsure: it may have been sent, so it isn't tried again.", "failed": "failed: it did not get through."}
TRIED = {"ready": "not run yet: Retry uses it"}  # how a try ended, where its status doesn't say


def home() -> Path:
    """The folder of all reports (APPLY_DIAGNOSES_DIR, else ~/.local/share/resume-builder/diagnoses), private to you."""
    folder = Path(os.environ.get("APPLY_DIAGNOSES_DIR") or Path.home() / ".local/share/resume-builder/diagnoses")
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    return folder


def _json(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, default=str)


def _app_commit() -> str:
    try:
        return subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def _new_folder(app: dict) -> Path:
    name = f"{dt.datetime.now():%Y-%m-%d-%H%M}-app{app['id']}-{(app['recipe'] or 'unknown').replace(':', '-')}"
    for n in range(1, 1000):
        folder = home() / (name if n == 1 else f"{name}-{n}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise FileExistsError(name)


def last_run(folder: Path) -> tuple[Evidence, str]:
    """What the last try in a report's folder left: its evidence and its error as written there. Both are empty when it
    got through."""
    tries = sorted(folder.glob("try-*"), key=lambda p: int(p.name.removeprefix("try-")))
    kept = {f.name: f.read_bytes() for f in (tries[-1].iterdir() if tries else ()) if f.is_file()}
    text = {name: data.decode() for name, data in kept.items() if not name.endswith(".png")}
    return Evidence(
        form_shot=kept.get("form.png"), window_shot=kept.get("window.png"),
        html={name.removesuffix(".html"): page for name, page in text.items() if name.endswith(".html")},
        values=json.loads(text.get("values.json", "[]")), console=text.get("console.log", "").splitlines(),
        network=json.loads(text.get("network.json", "[]"))), text.get("error.txt", "")


class Report:
    def __init__(self, app: dict, failure, scratch: Path | None):
        """Start the folder for `app`, which failed with `failure` (a runner.Failure); `scratch` holds the CV sent, when
        it was just sent."""
        self.app, self.failure = app, failure
        self.job = store.get_job(app["job_id"]) or {}
        self.recipe = sites.pick_recipe(app["apply_url"], sites.load()["recorded"], forced=app["recipe"])
        self.diagnosis: dict = {}
        self.tries: list[dict] = []
        self.result = self.note = ""
        self.commit = _app_commit()
        self.folder = _new_folder(app)
        name, text = sites.source(self.recipe)
        self._write(name, text)
        for file in filter(Path.is_file, Path(scratch).iterdir() if scratch else ()):
            shutil.copy(file, self.folder)
        self._evidence(self.folder / "try-0", failure)
        self.save()

    # ---- what happens, as it happens
    def diagnosed(self, reply: dict) -> None:
        self.diagnosis = {k: reply.get(k, "") for k in ("cause", "sent", "permanent_fix")}
        self.save()

    def next_try(self) -> Path:
        """The folder of the try about to run."""
        folder = self.folder / f"try-{len(self.tries) + 1}"
        folder.mkdir(exist_ok=True)
        return folder

    def tried(self, kind: str, what: str, fix: dict | None, result: str, failure=None, *, message: str = "",
              code: str = "", original: str = "") -> None:
        """Add a try: the fix, how it ended, and what was seen when it failed again."""
        folder = self.next_try()
        if fix is not None:
            (folder / "fix.json").write_text(_json(fix), encoding="utf-8")
        if code:
            (folder / "recipe.py").write_text(code, encoding="utf-8")
            (folder / "recipe.diff").write_text("".join(difflib.unified_diff(
                original.splitlines(True), code.splitlines(True), "recipe.py", "recipe.py (rewritten)")), encoding="utf-8")
        if failure is not None:
            self._evidence(folder, failure)
            message = message or failure.message
        self.tries.append({"kind": kind, "what": what, "result": result, "message": message})
        self.save()

    def finish(self, result: str, note: str = "") -> None:
        self.result, self.note = result, note
        self.save()

    def summary(self) -> dict:
        """What the app keeps and shows of it (applications.diagnosis)."""
        return {"folder": str(self.folder), "cause": self.diagnosis.get("cause", ""),
                "sent": self.diagnosis.get("sent", ""), "permanent_fix": self.diagnosis.get("permanent_fix", ""),
                "result": self.result, "note": self.note, "tries": self.tries}

    # ---- the files
    def _write(self, name: str, text: str) -> None:
        (self.folder / name).write_text(text, encoding="utf-8")

    @staticmethod
    def _evidence(folder: Path, failure) -> None:
        folder.mkdir(exist_ok=True)
        seen = failure.evidence
        said = [f"The form says: {e}" for e in seen.errors] if seen else []
        lines = [failure.message, *said, "", failure.trace]
        (folder / "error.txt").write_text("\n".join(lines), encoding="utf-8")
        if seen is None:
            return
        for name, picture in (("form.png", seen.form_shot), ("window.png", seen.window_shot)):
            if picture:
                (folder / name).write_bytes(picture)
        for name, html in seen.html.items():
            (folder / f"{name}.html").write_text(html, encoding="utf-8")
        (folder / "values.json").write_text(_json(seen.values), encoding="utf-8")
        (folder / "console.log").write_text("\n".join(seen.console), encoding="utf-8")
        (folder / "network.json").write_text(_json(seen.network), encoding="utf-8")

    def save(self) -> None:
        f, seen = self.failure, self.failure.evidence
        self._write("report.json", _json({
            **self.summary(), "app_commit": self.commit, "chrome": seen.chrome if seen else "",
            "display": bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")), "settings": settings(),
            "application": {k: v for k, v in self.app.items() if k not in ("questions", "answers", "diagnosis")},
            "job": {k: self.job.get(k) for k in ("id", "title", "company", "location", "apply_url", "links", "posting")},
            "failure": {"message": f.message, "becomes": f.status, "page": seen.url if seen else "",
                        "title": seen.title if seen else "", "questions": f.questions, "answers": f.answers},
            "log": store.list_events(self.app["id"])}))
        self._write("report.md", self._text())

    def _text(self) -> str:
        app, seen = self.app, self.failure.evidence
        out = [f"# {self.job.get('title', '')} at {self.job.get('company', '')}: application {app['id']} failed", "",
               f"- **What failed:** {self.failure.message}",
               f"- **Recipe:** {self.recipe.name} (`{self.recipe.key}`)", f"- **Form:** {app['apply_url']}"]
        if seen:
            out += [f"- **Page at the failure:** {seen.title} ({seen.url})"] if seen.url else []
            out += [f"- **The form said:** {'; '.join(seen.errors)}"] if seen.errors else []
        out += ["", "## Cause", "", self.diagnosis.get("cause") or "Not diagnosed."]
        out += ["", "## Tries", ""] + ([f"{i}. **{'Repair steps' if t['kind'] == 'steps' else 'Rewritten recipe'}:** "
                                        f"{t['what']} → {TRIED.get(t['result'], t['result'])}{': ' + t['message'] if t['message'] else ''} "
                                        f"(`try-{i}/`)" for i, t in enumerate(self.tries, 1)] or ["None."])
        out += ["", "## Result", "", " ".join(filter(None, [RESULTS.get(self.result, self.result), self.note])) or "Still running."]
        out += ["", "## Suggested permanent fix", "", self.diagnosis.get("permanent_fix") or "None."]
        out += ["", "The original failure is in `try-0/`: screenshots, pages, what the form held (`values.json`), what "
                "was sent (`network.json`), the console and the error. `report.json` has the questions, answers, "
                "settings and log.", ""]
        return "\n".join(out)
