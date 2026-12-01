#!/usr/bin/env python3
"""Build the resume-parts table and keyword index from the resumes, and store them in Postgres.

Inputs come from the database (profile, keyword dictionary, custom parts, status overrides, LLM verdict cache); the
source resumes are read from --root.

Usage:
  .venv/bin/python tools/build_components.py [--root "reference material"] [--llm] [--estimate]
      [--provider gemini|groq|nvidia|bedrock] [--batch-size 40] [--concurrency 4] [--reverse]
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.extract import load_sources, split_sections  # noqa: E402
from tools.keywords import INDEX_COLUMNS, build_keyword_index, coverage, parse_keywords, skill_token_stats, tag_keywords  # noqa: E402
from tools.library import GUI_NOTE, apply_custom, custom_status  # noqa: E402
from tools.llm import (GEMINI_FREE_MODELS, GEMINI_MODEL, MODEL, LLMUnavailable, classify_parts, estimate,  # noqa: E402
                       groq_models, load_env_file, make_client, nvidia_models, spend_usd)
from tools.parts import Row, extract_parts, merge_parts  # noqa: E402
from tools.status import compute_status  # noqa: E402

STATUS_ORDER = ("verified", "unconfirmed", "embellished", "unsupported", "incorrect", "unreviewed")



def _parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default="reference material")
    ap.add_argument("--llm", action="store_true", help="call the LLM for parts with no cached verdict")
    ap.add_argument("--estimate", action="store_true", help="print the projected LLM cost and stop")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--batch-size", type=int, default=40, help="parts per LLM request")
    ap.add_argument("--provider", choices=("gemini", "groq", "nvidia", "bedrock"), default="gemini",
                    help="LLM backend for --llm")
    ap.add_argument("--reverse", action="store_true",
                    help="send batches from the end of the queue (run a second provider alongside without overlap)")
    ap.add_argument("--env-file", default=str(ROOT / ".env"),
                    help="KEY=VALUE file with DATABASE_URL and LLM keys (does not override the environment)")
    return ap.parse_args(argv)


def _report(docs, skipped, parts, rows) -> str:
    kinds = Counter(Path(d.path).suffix.lower().lstrip(".") for d in docs)
    tracks = Counter(d.track for d in docs)
    missing = [d.path for d in docs if d.track != "cover_letter"
               and (not split_sections(d.paras)["experience"] or not split_sections(d.paras)["education"])]
    lines = [
        f"Sources parsed: {len(docs)} ({', '.join(f'{k}={v}' for k, v in sorted(kinds.items()))})",
        "Tracks: " + ", ".join(f"{k}={v}" for k, v in sorted(tracks.items())),
        f"Skipped: {len(skipped)}" + "".join(f"\n  - {p}: {why}" for p, why in skipped),
        f"Parts extracted: {len(parts)} -> unique rows: {len(rows)}",
        "Rows per section: " + ", ".join(f"{k}={v}" for k, v in Counter(r.section for r in rows).items()),
        f"Resumes missing experience/education: {len(missing)}" + "".join(f"\n  - {m}" for m in missing),
    ]
    return "\n".join(lines)


@dataclass
class BuildResult:
    exit_code: int
    rows: list[Row] | None  # None when only estimating
    index: list[dict] | None  # None without a keyword dictionary
    report: str


def run_build(root, *, profile: dict | None, keywords_data: dict | None, custom: dict, overrides: dict, cache,
              llm: bool = False, estimate_only: bool = False, provider: str = "gemini", batch_size: int = 40,
              concurrency: int = 4, reverse: bool = False) -> BuildResult:
    """Parse the resumes under `root` into parts, tag keywords, decide statuses and build the keyword index."""
    docs, skipped = load_sources(root)
    parts = [p for d in docs for p in extract_parts(d)]
    rows = apply_custom(merge_parts(parts), custom)
    chosen = custom_status(custom)
    notes = []

    keywords = parse_keywords(keywords_data) if keywords_data else None
    if keywords:
        for r in rows:
            r.keywords = tuple(tag_keywords(f"{r.label} {r.text}", keywords))
        ratio, unmapped = coverage(skill_token_stats(rows), keywords)
        notes.append(f"Keyword coverage of skill tokens: {ratio:.1%} ({len(keywords)} keywords; "
                     f"{sum(unmapped.values())} unmapped occurrences)")
        notes.extend(f"  unmapped: {t!r} x{n}" for t, n in unmapped.most_common(25))

    exit_code = 0
    if profile is not None:
        kw_list = keywords or []
        model = {"gemini": os.environ.get("GEMINI_MODEL", GEMINI_MODEL), "groq": groq_models()[0],
                 "nvidia": nvidia_models()[0]}.get(provider, MODEL)
        accept = [*GEMINI_FREE_MODELS, *groq_models(), *nvidia_models()]  # verdicts from any of the free models count
        if estimate_only:
            est = estimate(rows, profile, kw_list, cache, batch_size=batch_size, model=model, accept_models=accept)
            return BuildResult(0, None, None, (
                f"LLM estimate ({model}): {est['uncached']} uncached parts in {est['batches']} batches; "
                f"~{est['input_tokens']:,} input / ~{est['output_tokens']:,} output tokens; ~${est['usd']} (approximate)"))
        client = None
        if llm:
            try:
                client = make_client(provider)
            except LLMUnavailable as e:
                return BuildResult(2, None, None, f"Cannot call the LLM: {e}")
        usage: Counter = Counter()
        verdicts, complete = classify_parts(rows, profile, kw_list, client, cache, batch_size=batch_size,
                                            concurrency=concurrency, usage=usage, model=model, accept_models=accept,
                                            reverse=reverse)
        for r in rows:
            v = verdicts.get(r.part_id)
            if v:
                r.keywords = tuple(sorted(set(r.keywords) | set(v.keywords)))
            saved = (r.profile_facts, r.claim_group)
            r.status, r.status_note, facts, r.claim_group = compute_status(
                r, v, profile, overrides.get("guards", []), overrides.get("overrides", {}))
            r.profile_facts = tuple(facts)
            if r.part_id in chosen:  # added in the app with a chosen status: that choice wins
                r.status, r.status_note = chosen[r.part_id]["status"], GUI_NOTE
            if not r.profile_facts and not r.claim_group:  # app parts keep the facts and claim they were saved with
                r.profile_facts, r.claim_group = saved
        dist = Counter(r.status for r in rows)
        notes.append("Status: " + ", ".join(f"{s}={dist[s]}" for s in STATUS_ORDER if dist[s]))
        if usage:
            notes.append(f"LLM usage this run ({model}): {dict(usage)} ~ ${spend_usd(usage, model)} (approximate)")
        if not complete:
            notes.append("LLM run stopped early (credentials, access or region). Finished batches are cached; re-run to resume.")
            exit_code = 3

    index = None
    if keywords:
        tiers = {s["name"]: s["tier"] for s in (profile or {}).get("skillInventory", [])}
        index = build_keyword_index(rows, keywords, tiers)
    report = "\n".join([_report(docs, skipped, parts, rows), *notes])
    return BuildResult(exit_code, rows, index, report)


def main(argv=None) -> int:
    args = _parse_args(argv)
    load_env_file(args.env_file)
    from backend import store
    result = run_build(args.root, profile=store.get_profile()[1], keywords_data=store.get_doc("keywords"),
                       custom=store.get_doc("custom_parts", {}), overrides=store.get_doc("status_overrides", {}),
                       cache=store.PgCache(), llm=args.llm, estimate_only=args.estimate, provider=args.provider,
                       batch_size=args.batch_size, concurrency=args.concurrency, reverse=args.reverse)
    if result.rows is not None:
        store.write_build(result.rows, result.index)
    print(result.report)
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
