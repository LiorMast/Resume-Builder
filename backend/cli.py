"""Command-line tools: moving data between the old files and Postgres, and the job feed.

  .venv/bin/flask --app backend import-files [--replace]   # one-time: components/ and profile/ into the database
  .venv/bin/flask --app backend export-files --out DIR     # the database back out, in the same file formats
  .venv/bin/flask --app backend fetch-jobs                 # fetch the followed companies' open jobs (cron-friendly)
  .venv/bin/flask --app backend list-jobs [--top 20] [--window week] [--preset NAME]   # the best matches
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
import tempfile
from pathlib import Path

import click

from backend import store
from backend.feed import data as feed_data
from backend.evaluate import TECH_CATEGORIES, evaluate
from backend.feed.boards import is_enabled
from backend.feed.filters import WINDOWS, feed
from backend.feed.pool import job_from_dict
from backend.resumes import options_for
from tools.generate import backed_keywords
from tools.keywords import INDEX_COLUMNS
from tools.library import load_custom, write_part_dicts
from tools.matching import load_parts
from tools.profile_edit import dump_profile
from tools.repository import load_repository

ROOT = Path(__file__).resolve().parent.parent
JSON_DOCS = {"keywords": 1, "titles": 1, "custom_parts": 2, "status_overrides": 2,
             "generate_defaults": 2}  # name -> indent
INT_INDEX_COLUMNS = ("n_parts", "n_verified", "n_resumes")
FEED_DOCS = {"feed_profile": "search_profile", "feed_companies": "companies", "feed_presets": "presets",
             "feed_board_skips": "board_skips"}  # -> jobs/


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _mtime(path: Path) -> dt.datetime:
    return dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC)


def _profile_files(profile_dir: Path) -> list[Path]:
    """Backups oldest first, then the current profile."""
    current = sorted(p for p in profile_dir.glob("*.json"))
    backups = sorted((profile_dir / "backups").glob("*.json")) if (profile_dir / "backups").is_dir() else []
    return backups + current[:1]


def import_files(components: Path, profile_dir: Path, *, echo=print) -> None:
    for path in _profile_files(profile_dir):
        store.add_profile_version(_read_json(path), _mtime(path))
        echo(f"profile: {path.name}")
    for name in JSON_DOCS:
        value = _read_json(components / f"{name}.json")
        if value is not None:
            store.put_doc(name, value)
            echo(f"{name}.json")
    parts_csv = components / "resume_parts.csv"
    if parts_csv.exists():
        store.save_library(load_custom(components / "custom_parts.json"), load_parts(parts_csv))
        store.put_doc("built_at", _mtime(parts_csv).isoformat())
        echo(f"resume_parts.csv: {len(store.load_parts())} parts")
    index_csv = components / "keyword_index.csv"
    if index_csv.exists():
        with open(index_csv, encoding="utf-8-sig", newline="") as f:
            index = [{**r, **{k: int(r[k] or 0) for k in INT_INDEX_COLUMNS}} for r in csv.DictReader(f)]
        store.write_index(index)
        echo(f"keyword_index.csv: {len(index)} keywords")
    cache_file = components / "llm_cache.jsonl"
    if cache_file.exists():
        entries = {}
        for line in cache_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                entries[rec["key"]] = rec["value"]  # the latest line for a key wins
        store.import_llm_cache(entries)
        echo(f"llm_cache.jsonl: {len(entries)} verdicts")
    by_posting: dict[str, int] = {}
    for rec in reversed(load_repository(components / "resumes")):  # oldest first
        job_id = by_posting.get(rec["posting"])
        if job_id is None:
            job_id = by_posting[rec["posting"]] = store.create_job(title=rec.get("title", ""), posting=rec["posting"])
        store.save_version(job_id, rec)
    if by_posting:
        echo(f"saved resumes: {len(by_posting)} jobs")
    import_feed(components.parent / "jobs", echo=echo)


def import_feed(folder: Path, *, echo=print) -> None:
    """The job feed's settings and kept postings, as export_feed wrote them."""
    for key, name in FEED_DOCS.items():
        value = _read_json(folder / f"{name}.json")
        if value is not None:
            store.put_doc(key, value)
            echo(f"jobs/{name}.json")
    kept = _read_json(folder / "kept.json") or []
    if kept:
        feed_data.save_pool({k["job"]["id"]: job_from_dict(k["job"]) for k in kept})
        for k in kept:
            if k["status"]:
                store.set_feed_status(k["job"]["id"], k["status"])
        echo(f"jobs/kept.json: {len(kept)} postings")


def export_feed(folder: Path, *, echo=print) -> None:
    """The feed's settings, and the postings worth keeping: saved ones and those added by hand (the rest are fetched
    again)."""
    folder.mkdir(parents=True, exist_ok=True)
    for key, name in FEED_DOCS.items():
        value = store.get_doc(key)
        if value is not None:
            (folder / f"{name}.json").write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n",
                                                 encoding="utf-8")
    kept = [{"status": r["status"], "job": r["data"]} for r in store.load_feed()
            if r["status"] == "saved" or r["data"].get("source") == "manual"]
    (folder / "kept.json").write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    echo(f"jobs/: search profile, companies, saved filters, {len(kept)} kept postings")


def _profile_name(profile: dict) -> str:
    name = re.sub(r"\W+", "_", str(profile.get("basics", {}).get("name", "")).casefold()).strip("_")
    return f"{name or 'profile'}_profile.json"


def export_files(out: Path, *, echo=print) -> None:
    components, profile_dir = out / "components", out / "profile"
    components.mkdir(parents=True, exist_ok=True)
    _, profile = store.get_profile()
    if profile is not None:
        profile_dir.mkdir(parents=True, exist_ok=True)
        (profile_dir / _profile_name(profile)).write_text(dump_profile(profile), encoding="utf-8")
        echo(f"profile/{_profile_name(profile)}")
    for name, indent in JSON_DOCS.items():
        value = store.get_doc(name)
        if value is not None:
            (components / f"{name}.json").write_text(json.dumps(value, indent=indent, ensure_ascii=False) + "\n",
                                                     encoding="utf-8")
            echo(f"components/{name}.json")
    write_part_dicts(store.load_parts(), components / "resume_parts.csv")
    with open(components / "keyword_index.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=INDEX_COLUMNS, quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(store.load_index())
    with open(components / "llm_cache.jsonl", "w", encoding="utf-8") as f:
        for key, value in store.llm_cache_items():
            f.write(json.dumps({"key": key, "value": value}, ensure_ascii=False) + "\n")
    versions = store.list_versions(with_resume=True)
    if versions:
        (components / "resumes").mkdir(exist_ok=True)
    for v in versions:
        rec = {"id": v["content_id"], "saved_at": v["saved_at"], "title": v["title"], "posting": v["posting"],
               "posting_keywords": v["posting_keywords"], "resume": v["resume"]}
        (components / "resumes" / f"{v['content_id']}.json").write_text(
            json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    echo(f"components/: parts, keyword index, LLM cache, {len(versions)} saved resumes")
    export_feed(out / "jobs", echo=echo)


def apply_dry_run(job_id: int, *, echo=print) -> None:
    """Fill the job's application form with its current resume without sending it; print what was filled."""
    from backend import resumes
    from backend.api.versions import _save
    from backend.apply import worker

    job = store.get_job(job_id)
    if job is None:
        raise click.ClickException(f"There is no job {job_id}.")
    try:
        version = _save(job, resumes.job_resume(job))
        app = store.create_application(job_id, version["id"], mode="review", dry_run=True)
    except resumes.NoProfile:
        raise click.ClickException("There is no profile yet: import your files first (flask import-files).") from None
    except store.ApplicationActive as e:
        raise click.ClickException(f"Application {e.app_id} for this job is still in progress.") from None
    store.update_application(app["id"], status="preparing")
    worker.run_in_foreground(app["id"])
    got = store.get_application(app["id"])
    echo(f"Application {got['id']}: {got['status']} with the {got['recipe']} recipe at {got['apply_url']}")
    for q, a in zip(got["questions"], got["answers"]):
        flags = ", required" if q.get("required") else ""
        echo(f"  {q['label']} [{q['kind']}{flags}] = {a['value']!r} ({a['source']}{', known' if a['known'] else ''})")
    for line in (got["needs"], got["error"] and f"Error: {got['error']}"):
        if line:
            echo(line)
    if found := got["diagnosis"]:
        echo(f"Diagnosis: {found['cause'] or found['note']}")
        echo(f"Report: {found['folder']}")
    shots = [e for e in store.list_events(got["id"]) if e["has_shot"]]
    if shots:
        path = Path(tempfile.gettempdir()) / f"resume-builder-apply-{got['id']}.png"
        path.write_bytes(store.event_shot(got["id"], shots[-1]["id"]))
        echo(f"Screenshot: {path}")


def register(app) -> None:
    @app.cli.command("import-files")
    @click.option("--replace", is_flag=True, help="Delete what the database holds first.")
    @click.option("--components", default=str(ROOT / "components"), show_default=True)
    @click.option("--profile-dir", default=str(ROOT / "profile"), show_default=True)
    def import_cmd(replace: bool, components: str, profile_dir: str) -> None:
        """Load components/ and profile/ into the database (one time)."""
        if not store.is_empty():
            if not replace:
                raise click.ClickException("The database already holds data; pass --replace to start over.")
            store.clear_all()
        import_files(Path(components), Path(profile_dir), echo=click.echo)

    @app.cli.command("export-files")
    @click.option("--out", required=True, help="Folder to write components/ and profile/ into.")
    def export_cmd(out: str) -> None:
        """Write the database out in the old file formats (backup, or to commit keywords.json)."""
        export_files(Path(out), echo=click.echo)

    @app.cli.command("apply-dry-run")
    @click.argument("job_id", type=int)
    def apply_dry_run_cmd(job_id: int) -> None:
        """Fill a job's application form without sending it, and show what was filled."""
        apply_dry_run(job_id, echo=click.echo)

    @app.cli.command("fetch-jobs")
    def fetch_jobs_cmd() -> None:
        """Fetch open jobs from every followed company into the job feed (cron-friendly)."""
        if not any(is_enabled(c) for c in feed_data.companies()):
            raise click.ClickException("No companies yet: add some on the Job search setup page.")
        r = feed_data.refresh()
        click.echo(f"{r['fetched']} open jobs fetched: {r['added']} new, {r['updated']} updated, {r['pruned']} "
                   f"closed removed. {r['total']} jobs in the pool.")
        for company, err in r["errors"].items():
            click.echo(f"  ! {company}: {err}")

    @app.cli.command("evaluate-resumes")
    @click.option("--category", "categories", multiple=True, help="A job category (repeatable; default: tech).")
    @click.option("--top", default=12, show_default=True, help="How many keywords and headlines to list.")
    def evaluate_cmd(categories: tuple[str, ...], top: int) -> None:
        """Build a resume for every feed posting in the categories and report how well they fit."""
        d = store.data()
        if d.profile is None:
            raise click.ClickException("There is no profile yet: run import-files first.")
        wanted = set(categories or TECH_CATEGORIES)
        jobs, _, _ = feed_data.load_pool()
        r = evaluate([j for j in jobs.values() if j.category in wanted], d.profile, d.rows, d.keywords,
                     d.titles, options_for({}))
        if not r["postings"]:
            raise click.ClickException("No postings to test in those categories: fetch some with fetch-jobs.")
        click.echo(f"{r['postings']} postings ({', '.join(sorted(wanted))}).")
        click.echo(f"The resume shows a median {r['coverage']:.0%} of a posting's keywords; the profile backs "
                   f"{r['backed']:.0%} (the feed score). Repeated bullets: {r['repeated']}.")
        for label, counts in (("Headlines", r["headlines"]), ("Backed but not on the resume", r["lost"]),
                              ("Wanted but not backed", r["unbacked"])):
            click.echo(f"\n{label}:")
            for name, n in counts.most_common(top):
                click.echo(f"  {n:5}  {name}")

    @app.cli.command("list-jobs")
    @click.option("--top", default=20, show_default=True, help="How many to print.")
    @click.option("--window", type=click.Choice(list(WINDOWS)), help="Posted within (default: two_weeks).")
    @click.option("--preset", help="A saved filter set from the job feed.")
    def list_jobs_cmd(top: int, window: str | None, preset: str | None) -> None:
        """The job feed's best matches for your search profile."""
        presets = feed_data.presets()
        if preset and preset not in presets:
            raise click.ClickException(f"No saved filter set named {preset!r}. Saved: {', '.join(presets) or 'none'}.")
        facets = {**presets.get(preset or "", {}), **({"window": window} if window else {})}
        jobs, status, tags = feed_data.load_pool()
        d = store.data()
        results = feed(jobs.values(), feed_data.profile(), d.keywords, backed_keywords(d.profile, d.rows), status,
                       facets, tags=tags)
        for job, sc in results[:top]:
            pct = f"{sc.percent:>3}%" if sc.percent is not None else "  ? "
            click.echo(f"{pct}  {job.title} — {job.company} ({job.location or 'n/a'})  {job.url}")
        click.echo(f"{len(results)} matching job{'' if len(results) == 1 else 's'}.")
