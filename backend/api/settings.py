"""App-wide information and settings: counts, AI providers, resume defaults, JSON documents, rebuild."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from flask import jsonify

from backend import postings, resumes, store, themes
from backend.api import ApiError, body, bp
from backend.db import engine
from tools import llm
from tools.keywords import CATEGORIES, parse_keywords
from tools.status import SEVERITY

ROOT = Path(__file__).resolve().parents[2]
PROVIDERS = {"gemini": ("GEMINI_API_KEY",), "groq": ("GROQ_API_KEY",), "nvidia": ("NVIDIA_API_KEY",),
             "claude": ()}  # AI provider: the keys it needs in .env (Claude runs through Claude Code instead)
REBUILD_INPUTS = ("keywords", "status_overrides")  # documents whose changes need a rebuild


def provider_ready(name: str) -> bool:
    """Every key the provider needs is set, and for Claude, Claude Code (`claude`) is on the PATH."""
    if name == "claude" and not shutil.which(llm.CLAUDE_COMMAND):
        return False
    return all(os.environ.get(k) for k in PROVIDERS[name])


def _when(iso: str | None) -> dt.datetime:
    return dt.datetime.fromisoformat(iso) if iso else dt.datetime.min.replace(tzinfo=dt.UTC)


def rebuild_needed() -> bool:
    """True when the profile, keyword dictionary or status overrides changed after the last build."""
    times = store.doc_times()
    if "built_at" not in times:
        return False
    versions = store.profile_versions_list()
    changed = [times.get(k) for k in REBUILD_INPUTS] + [versions[0]["saved_at"] if versions else None]
    return max(_when(t) for t in changed) > _when(times["built_at"])


@bp.get("/meta")
def meta():
    d = store.data()
    return jsonify({"parts": len(d.rows), "keywords": len(d.keywords), "jobs": len(store.list_jobs()),
                    "profile": d.profile is not None,
                    "providers": {p: provider_ready(p) for p in PROVIDERS},
                    "rebuild_needed": rebuild_needed(), "ocr_langs": postings.ocr_languages(),
                    "built_at": store.get_doc("built_at")})


@bp.get("/settings")
def get_settings():
    return jsonify({"generate_defaults": resumes.clean_options(store.get_doc("generate_defaults")),
                    "llm_provider": store.get_doc("llm_provider", llm.DEFAULT_PROVIDER)})


@bp.put("/settings")
def put_settings():
    data = body()
    if "generate_defaults" in data:
        store.put_doc("generate_defaults", resumes.clean_options(data["generate_defaults"]))
    if "llm_provider" in data:
        if data["llm_provider"] not in PROVIDERS:
            raise ApiError(400, f"Unknown provider; use one of {', '.join(PROVIDERS)}.")
        store.put_doc("llm_provider", data["llm_provider"])
    return get_settings()


@bp.get("/themes")
def list_themes():
    return jsonify(themes.all_themes())


# ---------------------------------------------------------------- documents edited as JSON
def _check_keywords(value) -> list[str]:
    if not isinstance(value, dict):
        return ["The dictionary must be an object of keyword: {category, aliases}."]
    errs = []
    for name, entry in value.items():
        if not isinstance(entry, dict):
            errs.append(f"{name}: must be an object.")
        elif entry.get("category") not in CATEGORIES:
            errs.append(f"{name}: category must be one of {', '.join(CATEGORIES)}.")
        elif not isinstance(entry.get("aliases", []), list) or not all(isinstance(a, str) for a in entry["aliases"]):
            errs.append(f"{name}: aliases must be a list of text.")
    if not errs:
        try:
            parse_keywords(value)
        except re.error as e:
            errs.append(f"A pattern is not a valid regular expression: {e}")
    return errs


def _check_overrides(value) -> list[str]:
    if not isinstance(value, dict) or not isinstance(value.get("guards", []), list) \
            or not isinstance(value.get("overrides", {}), dict):
        return ['Expected {"guards": [...], "overrides": {...}}.']
    errs = []
    for i, g in enumerate(value.get("guards", [])):
        if not isinstance(g, dict) or g.get("status") not in SEVERITY:
            errs.append(f"guards[{i}]: status must be one of {', '.join(SEVERITY)}.")
            continue
        try:
            re.compile(g.get("regex", ""))
        except re.error as e:
            errs.append(f"guards[{i}]: not a valid regular expression ({e}).")
    for pid, o in value.get("overrides", {}).items():
        if not isinstance(o, dict) or o.get("status") not in SEVERITY:
            errs.append(f"overrides.{pid}: status must be one of {', '.join(SEVERITY)}.")
    return errs


JSON_DOCS = {"keywords": (_check_keywords, {}), "status_overrides": (_check_overrides, {"guards": [], "overrides": {}})}


@bp.get("/settings/json/<key>")
def get_json_doc(key: str):
    if key not in JSON_DOCS:
        raise ApiError(404, "Unknown document.")
    return jsonify({"value": store.get_doc(key, JSON_DOCS[key][1])})


@bp.put("/settings/json/<key>")
def put_json_doc(key: str):
    if key not in JSON_DOCS:
        raise ApiError(404, "Unknown document.")
    value = body().get("value")
    problems = JSON_DOCS[key][0](value)
    if problems:
        raise ApiError(400, "Fix these before saving.", problems=problems)
    store.put_doc(key, value)
    return jsonify({"value": value})


# ---------------------------------------------------------------- rebuild
@bp.post("/rebuild")
def rebuild():
    """Run tools/build_components.py (offline, cached verdicts only); with estimate, only the LLM cost estimate."""
    args = ["--estimate"] if body().get("estimate") else []
    env = {**os.environ, "DATABASE_URL": engine().url.render_as_string(hide_password=False)}
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "build_components.py"), *args], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=900)
    return jsonify({"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()})
