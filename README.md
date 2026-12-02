# Resume Builder

Tools that turn a stack of job-tailored resumes into reusable, fact-checked building blocks:

- **A canonical profile** (`profile/lior_masturov_profile.json`, JSON Resume v1 plus extensions): jobs, education,
  projects and skills, with every fact marked `verified` or `unconfirmed`.
- **A resume-parts table** (`components/resume_parts.csv`): every unique summary, bullet, project write-up and
  skills line found in the resumes, tagged with keywords and a fact-check status (`verified`, `embellished`,
  `incorrect` …) decided by an LLM against the profile.
- **A keyword index** (`components/keyword_index.csv`) and dictionary (`components/keywords.json`, English and
  Hebrew aliases) for matching job postings to parts.

A local web app (React on a Flask API, Postgres for storage) tracks the jobs you apply to and builds a tailored resume
for each one from `verified` facts and parts.

## Privacy

This repository holds the code, tests, docs and keyword dictionary only. Your profile, parts, verdict cache, jobs and
saved resumes live in a Postgres database in a Docker volume outside the repository; the source resumes stay in
`reference material/`. `.gitignore` keeps all of them, `.env` and any exports out. The app answers on 127.0.0.1 only
unless you start it with `scripts/serve-lan.sh`, which lets other devices in with an access key.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r tools/requirements.txt
npm --prefix frontend install
cp .env.example .env              # then add a GEMINI_API_KEY, GROQ_API_KEY and/or NVIDIA_API_KEY
make db                           # Postgres 18 on 127.0.0.1:5433 (docker compose) + migrations
.venv/bin/flask --app backend import-files    # one time: components/ and profile/ into the database
sudo apt install tesseract-ocr tesseract-ocr-heb   # reading screenshots (Hebrew needs the -heb pack)
make test                         # pytest (DB tests use the resume_builder_test database) + frontend tests
```

`flask --app backend export-files --out DIR` writes the database back out in the old file formats, for a backup or to
commit changes to `components/keywords.json`.

## Running

```bash
make serve     # build the frontend and open http://127.0.0.1:8000
make dev       # Flask on :5000 + Vite on http://127.0.0.1:5173 with hot reload
scripts/serve-lan.sh   # also for your phone or laptop on the same network (or: make serve-lan)
```

On the LAN, other devices open the link the script prints once (`http://<this machine's IP>:8000/?key=…`); the key is
then kept in a cookie. The key is created in `.env` (`LAN_ACCESS_KEY`) the first time; delete that line to get a new
one, which locks out every device holding the old link. This machine needs no key. Anyone with the link can see and
change your data, so use it on a network you trust.

The parts build reads the source resumes and writes to the database:

```bash
.venv/bin/python tools/build_components.py              # rebuild parts and the keyword index (offline)
.venv/bin/python tools/build_components.py --estimate   # parts still lacking a verdict
.venv/bin/python tools/build_components.py --llm        # fact-check new parts with the LLM
.venv/bin/python tools/build_components.py --llm --provider nvidia --batch-size 6 --concurrency 1
```

### The app

- **Jobs**: every job you're tailoring a resume for. Add one by pasting its link (LinkedIn, AllJobs, Drushim or a
  company site): the app reads the posting from the page, or you paste its text or a screenshot (read with Tesseract,
  nothing is sent to an LLM), then fill in whatever it wasn't sure about. A link or posting you already have is
  spotted, and a second link can be attached to the same job.
- **A job** shows how many of the posting's keywords its resume covers (hover a keyword to see it highlighted on the
  page; click a missing one to find library sentences that would cover it) and the resume itself. Click any sentence
  to edit it: change the text, take an alternative from the library, or have the AI write three rewrites from the
  verified facts of that entry (the posting and contact details are never sent). Apply it to this resume only, save
  it to the library, or replace the original part or profile fact. Bullets can be removed, or added from the
  library. The side panel also keeps the job's notes, contacts, links and which saved version you sent, and lists
  resumes saved for similar jobs that you can start from. Downloads (.docx, .md) are saved as versions.
- **Resumes**: every saved version with the job and posting link it was made for.
- **Parts / Keywords**: the library, filterable, with fact-check statuses and keyword evidence.
- **Profile**: the facts every resume is built from, as forms (facts with a verified/unconfirmed switch, skills as a
  table) or raw JSON; each save is kept in the history and can be restored.
- **Settings**: resume defaults, the AI provider, rebuild, and the keyword dictionary and status rules as JSON.

The resumes are read from `reference material/` (not in the repo). [components/README.md](components/README.md)
documents every column, status, flag and provider option (Gemini, Groq, NVIDIA, Claude on Bedrock).

## Layout

| Path | Contents |
|---|---|
| `tools/extract.py` | .docx / .pdf / .txt → paragraphs → sections |
| `tools/parts.py` | sections → typed, deduplicated parts with stable ids |
| `tools/keywords.py` | keyword dictionary loading and matching, keyword index |
| `tools/llm.py` | LLM clients (Gemini, Groq, NVIDIA, Bedrock), verdict cache, classification, rewrites |
| `tools/status.py` | final status from verdict, profile, guards and overrides |
| `tools/build_components.py` | the parts build (`run_build`) and its command line |
| `tools/generate.py` | resume generator, hand changes (`apply_changes`), Markdown and .docx output |
| `tools/matching.py` | rank parts against a set of keywords |
| `tools/library.py` | parts added or replaced in the app, merged into every build |
| `tools/repository.py` | saved-resume records, suggestions for a new posting, retargeting |
| `tools/profile_edit.py` | profile validation |
| `backend/` | Flask app: `db.py` schema, `store.py` all database access, `resumes.py` a job's resume, `postings.py` reading postings, `api/` routes, `cli.py` import/export, `migrations/` Alembic |
| `frontend/` | React + TypeScript (Vite, Tailwind, shadcn/ui): `components/` shared pieces, `features/` per-area parts, `pages/` |
| `tests/` | pytest suite with fake LLM clients; DB and API tests against a test database |
