# Resume Builder

Tools that turn a stack of job-tailored resumes into reusable, fact-checked building blocks:

- **A canonical profile** (`profile/lior_masturov_profile.json`, JSON Resume v1 plus extensions): jobs, education,
  projects and skills, with every fact marked `verified` or `unconfirmed`.
- **A resume-parts table** (`components/resume_parts.csv`): every unique summary, bullet, project write-up and
  skills line found in the resumes, tagged with keywords and a fact-check status (`verified`, `embellished`,
  `incorrect` …) decided by an LLM against the profile.
- **A keyword index** (`components/keyword_index.csv`) and dictionary (`components/keywords.json`, English and
  Hebrew aliases) for matching job postings to parts.

A future resume builder can tag a job posting with the same dictionary and assemble a resume from `verified` parts
only.

## Privacy

This repository holds the code, tests, docs and keyword dictionary only. The source resumes, the profile, the parts
table, the LLM verdict cache and the per-part status overrides contain personal data, so `.gitignore` keeps them
out. The tests that need the profile are skipped when it is absent.

## Setup

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r tools/requirements.txt
cp .env.example .env        # then add a GEMINI_API_KEY, GROQ_API_KEY and/or NVIDIA_API_KEY
.venv/bin/python -m pytest -q   # never touches the network
```

## Running

```bash
.venv/bin/python tools/build_components.py              # rebuild the tables from cached verdicts (offline)
.venv/bin/python tools/build_components.py --estimate   # parts still lacking a verdict
.venv/bin/python tools/build_components.py --llm        # fact-check new parts with the LLM
.venv/bin/python tools/build_components.py --llm --provider nvidia --batch-size 6 --concurrency 1
```

### GUI

```bash
.venv/bin/streamlit run tools/gui.py
```

Opens a local web page with the pages in a sidebar. Generate and Match share one job-posting box, and what you
type or pick is kept when you switch pages.

- **Generate resume**: a complete, tailored English resume (.docx and .md). The profile supplies the structure,
  dates, education and `evidenced` skills; bullets are the posting-matching verified profile facts and resume
  sentences whose status is allowed (verified only by default; `unconfirmed`/`unreviewed` can be switched on and are
  marked in the preview). Paraphrases are removed. Keywords the resume cannot back up are listed as gaps. An optional
  button writes a tailored summary with the LLM from verified facts only (the posting itself is not sent).
  Turn on **Edit parts** to get an edit button beside the summary and each bullet. It opens an editor where you can
  change the text, swap in a similar part from the library (same job first, ranked by the posting's keywords), or
  have the LLM write three rewrites from that entry's verified facts. Apply the change to this resume only, add it
  to the library as a new part (marked verified unless you switch that off), or replace the original: a library
  part is retired in favour of the new one, and a profile fact gets the new text (a backup is kept). Library
  changes are stored in `components/custom_parts.json` and survive rebuilds.
- **Match parts**: pick the best-matching parts, section by section, into a draft and download it.
- **Parts**: filter and inspect every part (the table shows up to 1,000 rows at a time) and add parts to the draft.
- **Keywords**: the keyword index.
- **Profile**: edit the profile as a form or as raw JSON; saving keeps a backup.
- **Rebuild**: offline rebuild and LLM cost estimate; `--llm` runs stay on the command line.

The look comes from [streamlit-shadcn-ui](https://github.com/ObservedObserver/streamlit-shadcn-ui) components plus a
matching light/dark theme in `.streamlit/config.toml` (Streamlit reads it when started from the repo root). Fields
that may hold Hebrew stay native Streamlit widgets so the text reads right-to-left. The theme loads the Geist font
from Google Fonts and falls back to the system font offline.

The resumes are read from `reference material/` (not in the repo). [components/README.md](components/README.md)
documents every column, status, flag and provider option (Gemini, Groq, Claude on Bedrock).

## Layout

| Path | Contents |
|---|---|
| `tools/extract.py` | .docx / .pdf / .txt → paragraphs → sections |
| `tools/parts.py` | sections → typed, deduplicated parts with stable ids |
| `tools/keywords.py` | keyword dictionary loading and matching |
| `tools/llm.py` | LLM clients (Gemini, Groq, Bedrock), verdict cache, classification |
| `tools/status.py` | final status from verdict, profile, guards and overrides |
| `tools/build_components.py` | command-line entry point |
| `tools/generate.py` | resume generator: selection, Markdown and .docx output |
| `tools/matching.py` | rank parts against a set of keywords, assemble a draft |
| `tools/library.py` | parts added or replaced in the GUI (`custom_parts.json`), merged into every build |
| `tools/gui.py` | Streamlit GUI (pages) |
| `tools/gui_kit.py` | GUI styling, shared widgets and page-switch-safe state |
| `tests/` | pytest suite with fake LLM clients |
