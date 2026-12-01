"""Command-line tools for moving data between the old files and Postgres.

  .venv/bin/flask --app backend import-files [--replace]   # one-time: components/ and profile/ into the database
  .venv/bin/flask --app backend export-files --out DIR     # the database back out, in the same file formats
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
from pathlib import Path

import click

from backend import store
from tools.keywords import INDEX_COLUMNS
from tools.library import load_custom, write_part_dicts
from tools.matching import load_parts
from tools.profile_edit import dump_profile
from tools.repository import load_repository

ROOT = Path(__file__).resolve().parent.parent
JSON_DOCS = {"keywords": 1, "custom_parts": 2, "status_overrides": 2, "generate_defaults": 2}  # name -> indent
INT_INDEX_COLUMNS = ("n_parts", "n_verified", "n_resumes")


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
