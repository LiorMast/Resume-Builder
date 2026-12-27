# Resume components

Building blocks extracted from all of Lior's tailored resumes, fact-checked against
`profile/lior_masturov_profile.json` (the single source of truth). A resume builder should pick
parts by keyword and use only rows whose `status` is `verified`, unless Lior says otherwise.

## Files and where they live now

The web app keeps all of this in Postgres (see the main README); `flask --app backend export-files --out DIR` writes it
back out in exactly these formats, and `import-files` reads them in. The descriptions below hold for both forms.

| File (database) | Kind | What it is |
|---|---|---|
| `resume_parts.csv` (`parts`) | generated | One row per unique resume part (summary, bullet, project write-up, skills line …) |
| `keyword_index.csv` (`keyword_index`) | generated | One row per keyword: how many parts and resumes use it, and the best verified parts |
| `keywords.json` (`documents.keywords`) | curated | Keyword dictionary: canonical name → category, English/Hebrew aliases, optional regex. Edited in Settings; the repository copy is the seed |
| `titles.json` (`documents.titles`) | curated | Title dictionary: similar job titles, grouped, with the keywords that go with them. Edited in Settings; the repository copy is used until one is saved |
| `status_overrides.json` (`documents.status_overrides`) | curated | Deterministic guards and manual per-part corrections. Edited in Settings |
| `custom_parts.json` (`documents.custom_parts`) | written by the app | Parts added or replaced while editing a resume: `added` parts are merged into every build (a status chosen when saving wins over the fact-check), `retired` part ids are dropped |
| `resumes/` (`resume_versions`) | written by the app | Saved resume versions, each with the job and posting it was made for |
| `llm_cache.jsonl` (`llm_cache`) | generated | Every LLM verdict ever made; lets re-runs work offline and for free |

Generated data is rewritten on every build. Curated data is edited in Settings. The auto-apply data (`field_bank`, `recipes`,
`apply_settings` and the applications) has no file form: it holds personal data such as an ID number and values typed
into macros, so it stays in the database.

## Rebuilding

```bash
.venv/bin/python tools/build_components.py              # offline: uses cached verdicts only, costs nothing
.venv/bin/python tools/build_components.py --estimate   # how many parts lack a verdict, and the approximate cost
.venv/bin/python tools/build_components.py --llm        # send uncached parts to the LLM (Gemini by default)
.venv/bin/python -m pytest -q                           # tests (never touch the network)
```

`--llm` reads keys from the project's `.env` file (or `--env-file PATH`); variables already set in the shell win.

| Flag / variable | Meaning |
|---|---|
| `--provider gemini` (default) | Google Gemini REST API; needs `GEMINI_API_KEY` |
| `--provider groq` | Groq (OpenAI-compatible) API; needs `GROQ_API_KEY`. Free tier: 8K tokens/min and a daily token cap per model, so use `--batch-size 6` |
| `--provider nvidia` | NVIDIA API catalog (build.nvidia.com, OpenAI-compatible); needs `NVIDIA_API_KEY`. Default models Nemotron 3.5 Super VL and Nemotron 3 Nano Omni, with reasoning on; trial credits are rate-limited, so keep `--concurrency` low |
| `--provider claude` | Claude through Claude Code (`claude -p`, Opus 5.5, medium effort); needs `claude` on the PATH, signed in. It runs on your Claude plan, so `--estimate` shows $0 |
| `--batch-size N` | Parts per request (default 40). On the Gemini free tier use ~120: quota is counted per request |
| `--concurrency N` | Parallel requests (default 4; use 1–2 on the free tier) |
| `GEMINI_MODELS` | Comma-separated models to try in order. When one hits its daily quota or stays overloaded (HTTP 503), the run moves to the next. Default: `GEMINI_MODEL` (gemini-3.5-flash), then the other free Flash models |
| `GROQ_MODELS` | Comma-separated Groq models; requests alternate between them, and one that reaches its daily limit is dropped. Default: `openai/gpt-oss-120b,openai/gpt-oss-20b` (qwen models ignore the JSON schema) |
| `NVIDIA_MODELS` | Comma-separated NVIDIA models, rotated like `GROQ_MODELS`. Name more than one: free endpoints can be down for days, and a model that doesn't answer is skipped while another is left. Pick from the ones marked [Free Endpoint](https://build.nvidia.com/models?filters=nimType%3Anim_type_preview). Default: `nvidia/nemotron-3.5-super-vl-120b-a12b,nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` |
| `NVIDIA_THINKING` | `0` turns off Nemotron's reasoning mode (faster, fewer tokens). Default: on |
| `--reverse` | Send batches from the end of the queue, so a second provider can run alongside the first without overlap |
| `GEMINI_MIN_INTERVAL` | Minimum seconds between request starts (free-tier pacing, e.g. `7`) |

Free-tier example (two providers at once, from opposite ends of the queue):

```bash
GEMINI_MIN_INTERVAL=7 .venv/bin/python tools/build_components.py --llm --batch-size 120 --concurrency 2 &
.venv/bin/python tools/build_components.py --llm --provider groq --reverse --batch-size 6 --concurrency 2 &
```

Both append to the same cache; finish with an offline run (no `--llm`) to write the final CSVs.

Exit codes: `0` done; `2` LLM not configured; `3` run stopped early (all models out of quota, expired key, no
model access) — finished batches are already cached, so re-running later resumes where it stopped. Verdicts from
any of the free Gemini or Groq models are accepted from the cache.

New resumes added under `reference material/קורות חיים אוטומטי/` are picked up automatically; only their
new parts are sent to the LLM.

## `resume_parts.csv`

UTF-8 with BOM (opens correctly in Excel). List cells are joined with `"; "`.

| Column | Meaning |
|---|---|
| `part_id` | Stable id `<CODE>-<entity or gen>-<hash>`; depends only on the text, so it never changes between runs |
| `section` | Where the part came from (codes below) |
| `entity` | Profile id the part belongs to (job, project, degree …); empty for general parts |
| `group_heading` | Sub-heading the part sat under (e.g. "Technical Troubleshooting") |
| `label` | Bold lead-in of a bullet (e.g. "SQL Systems Support") |
| `text` | The part itself, without the label |
| `lang` | `en` or `he` |
| `keywords` | Canonical keywords: dictionary matches plus the LLM's meaning-level matches |
| `status` | Fact-check result (below) |
| `status_note` | Why the part is not `verified` |
| `profile_facts` | Profile fact ids the part expresses |
| `claim_group` | Paraphrases of the same claim share this value (a fact id, or `<entity>:<claim-label>`) |
| `uses` | How many resumes contained the part |
| `tracks` | Role tracks of those resumes (`qa`, `devops`, `fullstack`, `it_support`, …) |
| `first_seen`, `last_seen` | Date range of those resumes |
| `sources` | The resume files, relative to `קורות חיים אוטומטי/` |

Section codes in `part_id`: TTL title · SUM summary · SEX/SRS/SAC summary expertise/responsibilities/achievements ·
KAC key achievement · EXH job header · EXG experience sub-heading · EXB experience bullet · EDU education line ·
CRS coursework · CRT certificate · MLH/MLD military header/description · PJH/PJD project header/description ·
SKL skills line · LNG languages · CVL cover-letter paragraph.

Entities: `ruppin_ta`, `reichman_ta`, `rapid_image`, `dell`, `idf_8153`, `ruppin_bsc`, `aws_cpe`, `migdal_or`,
`fertility_clinic`, `orchard`, `automotive_cicd`.

## Status

| Status | Meaning | Use in a resume? |
|---|---|---|
| `verified` | Backed by verified profile facts and evidenced skills only | Yes |
| `unconfirmed` | Relies on an unconfirmed fact, or names a skill not yet confirmed (see `status_note`) | Only after Lior confirms |
| `embellished` | Real basis, but inflated (years, leadership, scope, seniority) | No |
| `unsupported` | No basis in the profile (e.g. API work listed under a teaching-assistant job) | No |
| `incorrect` | Contradicts the profile (wrong dates, a duty Lior has rejected) | No |
| `unreviewed` | No verdict yet; run with `--llm` | No |

How a status is decided, in order:
1. A manual entry in `status_overrides.json` → `overrides` wins outright.
2. The LLM's verdict: `contradicts` → incorrect, `no_basis` → unsupported, `overstated` → embellished. Otherwise
   the part is `verified`, unless it relies on an `unconfirmed` profile fact or names a skill whose
   `skillInventory` tier is `listed` or `rare` (→ `unconfirmed`), or a skill with tier `rejected`, one Lior has
   not used (→ `unsupported`).
3. Guards in `status_overrides.json` → `guards` (regex rules such as "over N years") raise the status when they
   are more severe than the verdict.

## Changing facts

- **Confirm a fact:** in the profile, set its `status` to `"verified"` (and add its text to that job's
  `highlights`), then rebuild. This is free: verdicts are cached independently of fact status.
- **Confirm a skill:** set its `skillInventory` tier to `"evidenced"` and add a reason to `evidence`. Also free.
- **Add, remove or reword a fact, or change dates:** the fact sheet sent to the LLM changes, so every part is
  re-checked on the next `--llm` run (free on the Gemini free tier but slow — about 25 requests; with Claude Code it counts against your Claude plan's usage). Run `--estimate` first.
- **Correct a single verdict:** add `"<part_id>": {"status": "...", "note": "..."}` under `overrides`.

## `keywords.json`

`{"Canonical Name": {"category": "...", "aliases": ["...", "..."], "pattern": "optional regex"}}`.
Aliases match whole words, case-insensitively; Hebrew aliases also match with one prefix letter (ו ה ב ל מ ש כ).
`pattern` is used verbatim (case-sensitive unless it contains `(?i:...)`) for ambiguous names such as
`C`, `React` (not React Native), `.NET`, `LESS` and `Excel`. Use the same dictionary to tag job postings, so
postings and parts share one vocabulary.

## `titles.json`

`{"Backend Developer": {"aliases": ["Backend Engineer", "Backend", "..."], "keywords": ["Microservices", "..."]}}`.
A posting belongs to the group with the longest name or alias found in its title (hyphens count as spaces, case and
Hebrew gender endings such as `/ת` are ignored); on a tie the first group wins, and a title may be in one group only.
The name heads the resume when the posting has no readable English title. Aliases that name a role in English
("Backend Engineer", not "Backend") are offered as other titles for the resume. `keywords` are names from
`keywords.json`; they only choose between sentences that fit a posting equally well, and never count as asked for. Changes
apply at once, without a rebuild. The job feed suggests a new role's titles from the same groups.

## What is sent to the LLM

Only resume parts (contact lines are never parts) and a redacted fact sheet: facts, dates and skill names,
without name, contact details, location, assessment scores or fact statuses. The national ID number and street
address from the gradesheet are never stored anywhere in this project. Note: on the Gemini free tier, Google may
use submitted data to improve its products (Lior accepted this on 2026-11-18). Groq receives the same redacted data.

A posting whose job title is unclear is sent on its own (its title, the first 6,000 characters of its text and the
title dictionary's group names) to the provider chosen in Settings, to name the job.
