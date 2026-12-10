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
commit changes to `components/keywords.json`. It also writes the job feed's setup to `jobs/` (`search_profile.json`,
`companies.json`, `presets.json`) with the postings you saved or added by hand (`kept.json`); `import-files` reads
them back.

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

The job feed can also be fetched and read from the command line (for a cron job, say):

```bash
.venv/bin/flask --app backend fetch-jobs                          # fetch the companies you follow
.venv/bin/flask --app backend list-jobs --top 10 --window week    # best matches; --preset NAME uses saved filters
```

To test the resume builder on real postings, build a resume for every posting in the feed and see how well they fit:

```bash
.venv/bin/flask --app backend evaluate-resumes                   # tech postings; --category NAME (repeatable), --top N
```

It reports the median share of a posting's keywords the resume shows next to the share the profile backs (the feed
score), the number of repeated bullets, which headlines were picked, and the keywords postings ask for that nothing
backs. Use those as a list of what to learn or add to the profile.

### The app

- **Jobs**: every job you're tailoring a resume for. Add one by pasting its link (LinkedIn, AllJobs, Drushim or a
  company site): the app reads the posting from the page, or you paste its text or a screenshot (read with Tesseract,
  nothing is sent to an LLM), then fill in whatever it wasn't sure about. A link or posting you already have is
  spotted, and a second link can be attached to the same job.
- **A job** shows how many of the posting's keywords its resume covers (hover a keyword to see it highlighted on the
  page; click a missing one to find library sentences that would cover it) and the resume itself. Its headline is the
  saved title closest to the job's title (or the profile's label), no sentence appears twice, and keywords the
  posting asks for that your parts back up but no picked sentence shows are listed under SKILLS. Click any sentence
  to edit it: change the text, take an alternative from the library, or have the AI write three rewrites from the
  verified facts of that entry (the posting and contact details are never sent). Apply it to this resume only, save
  it to the library, or replace the original part or profile fact. Bullets can be removed, or added from the
  library. The side panel also keeps the job's notes, contacts, links and which saved version you sent, and lists
  resumes saved for similar jobs that you can start from. Downloads (.docx, .md) are saved as versions.
- **Job feed**: open jobs from the companies you follow, read from their public job boards (Greenhouse, Lever, Ashby,
  Comeet, SmartRecruiters), their careers site (Jobvite, SAP SuccessFactors, Radancy, or any page listing job links;
  Elbit's and Ness's sites through their own job feeds), GotFriends' job lists (a recruiting agency; follow a list's
  address, e.g. `www.gotfriends.co.il/jobslobby/software/graduate-with-high-honors/`), or their LinkedIn jobs
  (LinkedIn's pages for logged-out visitors). The keyword dictionary has Hebrew forms for its keywords, so Hebrew
  postings are scored too. Boards that list every country are searched in Israel unless the board names another place
  (`careers.example.com:GB`, `COMPANY_ID:Location`). Where a list carries no job text, a job's own page is read the
  first time it is seen, for at most 25 new jobs per company per fetch. LinkedIn requests are spaced 5 seconds apart,
  and when LinkedIn asks for a pause it is waited out. Postings found on several boards are shown once, and jobs no
  board lists for 60 days are dropped (saved ones are kept). The feed hides titles that match none of your roles and
  jobs your search profile rules out; the filter panel narrows it further by category, level, country (Israel by
  default, read from the posting's location), region and city, job type, work model, skills, years asked and language,
  each choice showing how many jobs it would leave. The search assistant turns a sentence ("junior python in Tel Aviv,
  no experience", or the same in Hebrew) into those filters, and a filter set can be saved by name. Each job is scored
  by the share of its dictionary keywords your resume backs up. Save it, remove it, or press Tailor resume to add it
  to Jobs with the posting filled in. A posting from anywhere else can be added by hand.
- **Job search setup**: the roles you're looking for (with suggested titles in English and Hebrew; level words such as
  "Junior" are ignored when matching titles, since the level is a filter of its own), what to rule out (levels, work
  models, job types, a from–to range of years asked, languages), and the companies to follow with their board names
  (and, for reference, a link to each one's careers page). Until you save your own list, the feed follows about 105
  companies hiring in Israel whose boards are public (`backend/feed/companies.json`). Keyword tags are found when
  postings are saved, so after a change to the keyword dictionary the scores catch up at the next fetch.
- **Resumes**: every saved version with the job and posting link it was made for.
- **Parts / Keywords**: the library, filterable, with fact-check statuses and keyword evidence.
- **Profile**: the facts every resume is built from. Every job, service, degree, certificate and project is listed
  with its title, place, years and how many of its facts are still unconfirmed; pick one to read and edit its facts
  (click a fact's mark to switch it between verified and unconfirmed), details and, under More details, its Hebrew
  names and rarely used fields. `+` adds an entry with a short form (ids are made for you); the box under the facts
  adds one per line; the skills search adds a skill it doesn't find. **Add from text** takes a pasted resume,
  LinkedIn section or notes and has the AI suggest new facts, entries and skills to tick through (your name, email,
  phone and profile links are removed first, claims you rejected are skipped, and suggested facts start unconfirmed).
  Changes save on their own, deletions can be undone, and the history keeps a version at least every ten minutes of
  editing; any of them can be restored. The whole profile can also be edited as JSON.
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
| `backend/` | Flask app: `db.py` schema, `store.py` all database access, `resumes.py` a job's resume, `postings.py` reading postings, `feed/` the job feed (boards, pool, filters, scoring, search assistant), `api/` routes, `cli.py` import/export, `migrations/` Alembic |
| `frontend/` | React + TypeScript (Vite, Tailwind, shadcn/ui): `components/` shared pieces, `features/` per-area parts, `pages/` |
| `tests/` | pytest suite with fake LLM clients; DB and API tests against a test database |
