#!/usr/bin/env python3
"""Build the resume-parts table (and, when their inputs exist, keywords and statuses).

Usage:
  .venv/bin/python tools/build_components.py [--root "reference material"] [--out components]
      [--profile profile/lior_masturov_profile.json] [--llm] [--estimate] [--concurrency 4]
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json  # noqa: E402
import os  # noqa: E402

from tools.extract import load_sources, split_sections  # noqa: E402
from tools.keywords import build_keyword_index, coverage, load_keywords, skill_token_stats, tag_keywords  # noqa: E402
from tools.llm import (GEMINI_FREE_MODELS, GEMINI_MODEL, MODEL, JsonlCache, LLMUnavailable, classify_parts, estimate,  # noqa: E402
                       groq_models, load_env_file, make_client, nvidia_models, spend_usd)  # noqa: E402
from tools.library import CSV_COLUMNS, GUI_NOTE, apply_custom, custom_status, load_custom  # noqa: E402
from tools.library import cell as _cell  # noqa: E402
from tools.parts import Row, extract_parts, merge_parts  # noqa: E402
from tools.status import compute_status  # noqa: E402

STATUS_ORDER = ("verified", "unconfirmed", "embellished", "unsupported", "incorrect", "unreviewed")

INDEX_COLUMNS = ["keyword", "category", "aliases", "profile_tier", "n_parts", "n_verified", "n_resumes", "sections",
                 "verified_part_ids"]


def write_csv(rows: list[Row], path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(CSV_COLUMNS)
        for r in rows:
            w.writerow([_cell(getattr(r, c)) for c in CSV_COLUMNS])


def write_dicts(dicts: list[dict], columns: list[str], path) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(dicts)


def _parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default="reference material")
    ap.add_argument("--out", default="components")
    ap.add_argument("--profile", default="profile/lior_masturov_profile.json")
    ap.add_argument("--llm", action="store_true", help="call the LLM for parts with no cached verdict")
    ap.add_argument("--estimate", action="store_true", help="print the projected LLM cost and stop")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--batch-size", type=int, default=40, help="parts per LLM request")
    ap.add_argument("--provider", choices=("gemini", "groq", "nvidia", "bedrock"), default="gemini",
                    help="LLM backend for --llm")
    ap.add_argument("--reverse", action="store_true",
                    help="send batches from the end of the queue (run a second provider alongside without overlap)")
    ap.add_argument("--env-file", default=str(Path(__file__).resolve().parent.parent / ".env"),
                    help="KEY=VALUE file with AWS_BEARER_TOKEN_BEDROCK / AWS_REGION (does not override the environment)")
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


def main(argv=None) -> int:
    args = _parse_args(argv)
    docs, skipped = load_sources(args.root)
    parts = [p for d in docs for p in extract_parts(d)]
    out = Path(args.out)
    custom = load_custom(out / "custom_parts.json")
    rows = apply_custom(merge_parts(parts), custom)
    chosen = custom_status(custom)
    profile_path = Path(args.profile)
    profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else None
    notes = []

    kw_path = out / "keywords.json"
    keywords = load_keywords(kw_path) if kw_path.exists() else None
    if keywords:
        for r in rows:
            r.keywords = tuple(tag_keywords(f"{r.label} {r.text}", keywords))
        ratio, unmapped = coverage(skill_token_stats(rows), keywords)
        notes.append(f"Keyword coverage of skill tokens: {ratio:.1%} ({len(keywords)} keywords; "
                     f"{sum(unmapped.values())} unmapped occurrences)")
        notes.extend(f"  unmapped: {t!r} x{n}" for t, n in unmapped.most_common(25))

    exit_code = 0
    if profile is not None:
        cache = JsonlCache(out / "llm_cache.jsonl")
        so_path = out / "status_overrides.json"
        so = json.loads(so_path.read_text(encoding="utf-8")) if so_path.exists() else {"guards": [], "overrides": {}}
        kw_list = keywords or []
        load_env_file(args.env_file)
        model = {"gemini": os.environ.get("GEMINI_MODEL", GEMINI_MODEL), "groq": groq_models()[0],
                 "nvidia": nvidia_models()[0]}.get(args.provider, MODEL)
        accept = [*GEMINI_FREE_MODELS, *groq_models(), *nvidia_models()]  # verdicts from any of the free models count
        if args.estimate:
            est = estimate(rows, profile, kw_list, cache, batch_size=args.batch_size, model=model, accept_models=accept)
            print(f"LLM estimate ({model}): {est['uncached']} uncached parts in {est['batches']} batches; "
                  f"~{est['input_tokens']:,} input / ~{est['output_tokens']:,} output tokens; ~${est['usd']} (approximate)")
            return 0
        client = None
        if args.llm:
            try:
                client = make_client(args.provider)
            except LLMUnavailable as e:
                print(f"Cannot call the LLM: {e}")
                return 2
        usage: Counter = Counter()
        verdicts, complete = classify_parts(rows, profile, kw_list, client, cache, batch_size=args.batch_size,
                                            concurrency=args.concurrency, usage=usage, model=model, accept_models=accept,
                                            reverse=args.reverse)
        for r in rows:
            v = verdicts.get(r.part_id)
            if v:
                r.keywords = tuple(sorted(set(r.keywords) | set(v.keywords)))
            saved = (r.profile_facts, r.claim_group)
            r.status, r.status_note, facts, r.claim_group = compute_status(
                r, v, profile, so.get("guards", []), so.get("overrides", {}))
            r.profile_facts = tuple(facts)
            if r.part_id in chosen:  # added in the GUI with a chosen status: that choice wins
                r.status, r.status_note = chosen[r.part_id]["status"], GUI_NOTE
            if not r.profile_facts and not r.claim_group:  # GUI parts keep the facts and claim they were saved with
                r.profile_facts, r.claim_group = saved
        dist = Counter(r.status for r in rows)
        notes.append("Status: " + ", ".join(f"{s}={dist[s]}" for s in STATUS_ORDER if dist[s]))
        if usage:
            notes.append(f"LLM usage this run ({model}): {dict(usage)} ~ ${spend_usd(usage, model)} (approximate)")
        if not complete:
            notes.append("LLM run stopped early (credentials, access or region). Finished batches are cached; re-run to resume.")
            exit_code = 3

    write_csv(rows, out / "resume_parts.csv")
    if keywords:
        tiers = {s["name"]: s["tier"] for s in (profile or {}).get("skillInventory", [])}
        write_dicts(build_keyword_index(rows, keywords, tiers), INDEX_COLUMNS, out / "keyword_index.csv")
    print(_report(docs, skipped, parts, rows))
    print("\n".join(notes))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
