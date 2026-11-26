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
cp .env.example .env        # then add a GEMINI_API_KEY and/or GROQ_API_KEY
.venv/bin/python -m pytest -q   # never touches the network
```

## Running

```bash
.venv/bin/python tools/build_components.py              # rebuild the tables from cached verdicts (offline)
.venv/bin/python tools/build_components.py --estimate   # parts still lacking a verdict
.venv/bin/python tools/build_components.py --llm        # fact-check new parts with the LLM
```

### GUI

```bash
.venv/bin/streamlit run tools/gui.py
```

Opens a local web page. Paste a job posting at the top, then use the tabs:

- **Generate resume**: a complete, tailored English resume (.docx and .md). The profile supplies the structure,
  dates, education and `evidenced` skills; bullets are the posting-matching verified profile facts and resume
  sentences whose status is allowed (verified only by default; `unconfirmed`/`unreviewed` can be switched on and are
  marked in the preview). Paraphrases are removed. Keywords the resume cannot back up are listed as gaps. An optional
  button writes a tailored summary with the LLM from verified facts only (the posting itself is not sent).

Other tabs: **Match parts** (pick the best-matching parts into a draft and download it), **Browse parts** (filter and inspect every part),
**Keywords** (the keyword index) and **Rebuild** (offline rebuild and LLM cost estimate; `--llm` runs stay on
the command line).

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
| `tools/gui.py` | Streamlit GUI |
| `tests/` | pytest suite with fake LLM clients |
