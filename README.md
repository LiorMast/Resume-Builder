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
unless you start it with `scripts/serve-lan.sh` or a tunnel, which let other devices in with an access key. What passes
through a Cloudflare tunnel is encrypted on the way, but Cloudflare itself could read it. The auto-apply data
(field bank, recorded macros, applications) is not part of any export. Outside the repository, the browser that sends
applications keeps its sign-ins in `~/.local/share/resume-builder/browser` (`APPLY_BROWSER_DIR` moves it), and each
failed application leaves a report in `~/.local/share/resume-builder/diagnoses` (`APPLY_DIAGNOSES_DIR` moves it). A
report holds personal data (your answers, screenshots, the CV) in plain files, readable only by you, until you delete it.
The themes you make or change are in `~/.local/share/resume-builder/themes` (`RESUME_THEMES_DIR` moves it).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r tools/requirements.txt   # needs the humanbrowser library cloned beside this folder (../humanbrowser)
npm --prefix frontend install
.venv/bin/playwright install chrome     # Google Chrome: fills and sends applications, and makes the PDFs (asks for sudo)
sudo apt install xvfb             # an invisible screen for the hidden browser (without it, it runs headless)
cp .env.example .env              # Claude Code, installed and signed in, needs no key; for others add their API key
make db                           # Postgres 18 on 127.0.0.1:5433 (docker compose) + migrations
.venv/bin/flask --app backend import-files    # one time: components/ and profile/ into the database
sudo apt install tesseract-ocr tesseract-ocr-heb   # reading screenshots (Hebrew needs the -heb pack)
# only for make serve-tunnel: Cloudflare's tunnel program (this is the one for x86-64 Linux)
curl -fLo ~/.local/bin/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
chmod +x ~/.local/bin/cloudflared
make test                         # pytest (DB tests use the resume_builder_test database) + frontend tests
```

`flask --app backend export-files --out DIR` writes the database back out in the old file formats, for a backup or to
commit changes to `components/keywords.json` and `titles.json`. It also writes the job feed's setup to `jobs/` (`search_profile.json`,
`companies.json`, `presets.json`) with the postings you saved or added by hand (`kept.json`); `import-files` reads
them back.

## Running

```bash
make serve     # build the frontend and open http://127.0.0.1:8000
make dev       # Flask on :5000 + Vite on http://127.0.0.1:5173 with hot reload
scripts/serve-lan.sh   # also for your phone or laptop on the same network (or: make serve-lan)
make serve-tunnel      # also from anywhere, through a free Cloudflare tunnel (scripts/serve-lan.sh --tunnel: both)
```

The tunnel gives the app an https address on the internet without an account or a domain. It prints a link with the
access key: open it once on each device, and share it with nobody, because it gives full access to your data. While a
tunnel is open this computer needs the key too, so open the link printed for it. The address is a new one at each start
and stops working when the app stops. For one that stays the same, run a tunnel of your own to port 8000 (a Cloudflare
tunnel on your domain, Tailscale Funnel, ngrok) and give the app its address:
`make serve ARGS="--tunnel https://jobs.example.com"`. To make every old link useless, delete `LAN_ACCESS_KEY` from
`.env` and start the app again.

Start the app from your desktop session, not over SSH: the browser that sends applications, Sign in to a site and the
macro recorder open windows there. Without a display the browser runs hidden, and an application that hits a captcha
waits for you until you start the app from the desktop.

Hiring sites check that a person is applying, often without showing anything (an invisible reCAPTCHA scores the
browser at Submit). The app's browser is Google Chrome started as you would start it, without the switches automation
tools add, with Playwright attached to it; the mouse travels to what it clicks and keys come at a person's pace.
Without Google Chrome, Playwright's Chromium (`.venv/bin/playwright install chromium`) is used instead. To be trusted
more, sign in to your Google account once with **Sign in to a site** (`https://accounts.google.com`). Hidden, the
browser runs as when shown, on an invisible screen (Xvfb), so checks see the same browser either way. Without Xvfb it
runs headless, which checks spot more often. This bot-check code (the clean Chrome, the human-paced mouse and keys,
the captcha boxes and picture puzzles) lives in the humanbrowser library (`../humanbrowser`), with its design in that
library's `docs/design.md`.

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

To try a job's application form without sending anything (it prints each answer and where it came from, and saves a
screenshot of the filled form; a form it can't fill is diagnosed and repaired as a real send would be, see
**Applications** below):

```bash
.venv/bin/flask --app backend apply-dry-run JOB_ID
```

Where an application's time goes is in `~/.local/share/resume-builder/logs/apply.log` (`APPLY_LOG_DIR` moves it): each
step as it starts and ends, every AI request that got no reply, and one line per application that adds it up. It holds
no questions or answers. To watch it live:

```bash
tail -f ~/.local/share/resume-builder/logs/apply.log
```

### The app

- **Jobs**: every job you're tailoring a resume for. Add one by pasting its link (LinkedIn, AllJobs, Drushim or a
  company site, also one behind Cloudflare's bot check such as NVIDIA's): the app reads the posting from the page, or
  you paste its text or a screenshot (read with Tesseract, nothing is sent to an LLM), then fill in whatever it wasn't
  sure about. A link or posting you already have is
  spotted, and a second link can be attached to the same job.
- **A job** shows how many of the posting's keywords its resume covers (hover a keyword to see it highlighted on the
  page; click a missing one to find library sentences that would cover it) and the resume itself. No sentence appears
  twice, and keywords the posting asks for that your parts back up but no picked sentence shows are listed under SKILLS. Click any sentence
  to edit it: change the text, take an alternative from the library, or have the AI write three rewrites from the
  verified facts of that entry (the posting and contact details are never sent). Apply it to this resume only, save
  it to the library, or replace the original part or profile fact. Bullets can be removed, or added from the library.
  **Add from profile** adds single facts, or a whole job or project that was left out: with its best facts, or with all
  of its verified ones, past the bullet limit. The side panel also keeps the job's notes, contacts, links and which
  saved version you sent, and lists resumes saved for similar jobs that you can start from. Downloads (.docx, .pdf,
  .md) are saved as versions.
  **The title** at the top is the posting's own, without level words, job numbers and the like ("24531 - Junior
  Deployment Engineer" gives "Deployment Engineer"). A posting with no readable English title gets the name of its group
  in the title dictionary (a Hebrew software tester posting gives "QA Engineer"). When that finds nothing either, the AI
  is asked once, when you open the job: it gets the posting's title and text, and nothing about you. If it finds none,
  the title is your profile's Headline. Click the title to take a similar one from its group or to type your own; it
  stays until you change the job's title. The group's keywords also choose between sentences that fit the posting
  equally well.
  **Theme** restyles and rearranges the resume (Classic, Modern, Compact, Academic and
  Sidebar; Banner, Forest, Coral and Midnight in strong colours), with a preview of each.
  The PDF, which is also what applications send, looks like the page; the .docx always has the plain Classic layout.
  A saved version keeps its theme.
- **Themes**: every theme on your own resume. Choose the default, which is the theme of every job whose options you
  haven't changed. Change a theme, or start a new one from it: font, sizes, spacing, colours, margins, the order of the
  sections and which go in a side column, or its CSS directly, beside a live page. A built-in theme you changed can be
  reset. Changing a theme changes every job and saved version that uses it, and one whose theme you delete shows in
  Classic. [themes/README.md](themes/README.md) has the details.
- **Applications**: **Send application** on a job saves the resume shown as a version and has the app fill the job's
  application form and send it in a browser of its own, while you move on to the next posting. Greenhouse, Comeet,
  Ashby, Lever, SmartRecruiters, Jobvite, Workday, SuccessFactors, GotFriends, Matrix, Entrypoint, AllJobs, Ness, Elbit,
  IBI, Sela and Bylith forms are built in, forms that run over several pages included (set a job's **Application form
  link** when the posting lives elsewhere). Workday and SuccessFactors are signed in to before applying, with the
  password Chrome saved: sign in once at each company with **Sign in to a site**, and let Chrome save it. AllJobs asks
  you to sign in yourself. Any other site needs a recorded macro. A box that signs you up for marketing, newsletters or
  a talent pool is never ticked.
  **LinkedIn Easy Apply** is built in too, but LinkedIn's terms forbid automation and it can restrict an account it
  suspects, so use it rarely. There the app works on at most 2 applications in 24 hours, only in a window you can see,
  with the mouse, wheel and keys at an unhurried person's pace (allow several minutes). It never sends without your
  review, even in Automatic mode, leaves every sign-in, code and captcha to you (the window waits 10 minutes), and only
  diagnoses a failure instead of trying again. The job's CV is uploaded each time the form is filled (once for your
  review, once to send) and stays in LinkedIn's list of your resumes. This lowers the risk; it can't remove it.
  Answers come from the field bank, an answer you approved before, or the AI (it maps a question to a bank field,
  picks an option or drafts free text; your contact details and sensitive values are never sent to it for this). When a
  Workday form has no option with an answer's words, the nearest one is picked and shown to you before anything is sent. In **Automatic** mode an
  application is sent unless something is new: an AI answer, an unconfirmed default, a missing required answer, or a
  site with no approved submission yet. In **Review** mode (Settings, or per send from the button's menu) every one
  stops before sending. A stopped application shows its answers, the resume and a screenshot of the filled form: edit
  any answer, choose **Save to bank** or **This job only** for each new one, and **Approve & send** (the form is filled
  again and sent). A captcha's check box ("I'm not a robot", hCaptcha's, Cloudflare's) is clicked for you, and a
  picture puzzle behind it is solved with a vision model: Qwen on Groq (`GROQ_API_KEY`), Claude through Claude Code
  (`claude -p`, signed in as you are there), Gemini (`GEMINI_API_KEY`) or NVIDIA's Nemotron Omni (`NVIDIA_API_KEY`),
  which see only the puzzle. When a site asks you to sign in, the app
  presses Sign in once with the password Chrome has saved for that site in the app's browser: Chrome fills it in, and the
  app never reads it. A puzzle they can't solve, an emailed code, or a sign-in with no saved password (or a refused one) sets
  an application aside under **Needs you** without holding up the rest; **I'm here: run it now** runs it again with the window shown, so you can solve it or
  type the code in the app. A send with no confirmation becomes **Unsure**, and you choose **Mark as sent** or
  **Submit again**: nothing is sent twice on its own. **Dry run** fills a form without sending it.
  An application that fails is diagnosed and repaired: the app saves a report, asks Claude (`claude -p`) for the cause
  and a fix, and applies again with the fix, up to 3 times (Settings changes that). The first tries add steps to what
  the app does on the page; the last one runs its code for that site rewritten. Claude sees everything here, your contact
  details included. An application that may have been sent is only diagnosed, and a fix that changes an answer waits for
  your review. The application shows the cause, each try and the folder with the report, which also suggests how to fix
  the code for good.
  When an application shown as sent (or **Check if sent**) didn't get through after all, press **It failed…** on it and
  say what went wrong. It becomes failed, the job is no longer marked as sent, and Claude looks into it with your words.
  Nothing is sent again until you press **Retry**, which uses the fix Claude prepared, if it found one.
  - **Batches**: tick postings in the job feed and press **Send**. It asks once, then queues an application for each, in
    the mode set in Settings (in **Review** mode every one stops for you); the resume is built when the job's turn comes.
    What you send, approve or retry yourself goes first, then the batch in the order you ticked it, then its LinkedIn
    postings, then second tries. A batch sent while one still has jobs queued or running joins it.
    A job that needs you waits at the end, and the next one starts. A failing one gets the fixes first, then goes to the
    end for one more try (without new fixes if some were tried); if that fails too it is **stuck**, and **Retry** is up
    to you. There is no second try where it can't help or could harm (a closed job, no link, LinkedIn), what may have
    been sent is never sent again on its own, and a job you mark as sent yourself while it waits is not sent.
    A window at the bottom right of every page shows each job's stage, how long its step has taken and what is wrong;
    pressing a row opens the application. It minimizes to one line and can be closed once nothing is queued or running.
    On a phone it is a line above the navigation that opens a drawer. **Stop** cancels what is still queued in one go;
    the job running is left to finish and gets no second try. A step without progress for 5 minutes is marked, and one
    in the browser is ended at 10: the job goes to the end for its one more try, without fixes, or is **Check if sent**
    if Submit was pressed.
    Starting the app goes on with the queue, a batch included, so keep the computer on until it is done. LinkedIn jobs
    need an unlocked desktop.
  - **Field bank**: what forms are filled with: your profile's details plus fields such as notice period, salary
    expectation or ID number, each with the wordings it has matched (they grow as you approve answers) and a
    sensitive flag. A seeded default is used without asking only once you **Confirm** it; **Missing only** lists what
    is still empty.
  - **Site macros**: **Sign in to a site** opens the app's browser so it keeps you signed in; let Chrome save the password
    there, and the app can sign in again by itself. **Record a macro** opens
    Playwright's recorder: apply once by hand and close it, then tie the values you typed to bank fields, pick the
    step that sends, and say which addresses it's for. The recording is only read, never run, and password steps are
    left out. **Test** fills a job's form with it without sending.
- **Job feed**: open jobs from the companies you follow, read from their public job boards (Greenhouse, Lever, Ashby,
  Comeet, SmartRecruiters), their careers site (Jobvite, SAP SuccessFactors, Radancy, or any page listing job links;
  Elbit's, Ness's and Amazon's sites through their own job feeds), GotFriends' job lists (a recruiting agency; follow a
  list's address, e.g. `www.gotfriends.co.il/jobslobby/software/graduate-with-high-honors/`), AllJobs searches (search
  on the site and follow the results' address; the first 90 jobs are read, 3 seconds between pages), or their LinkedIn
  jobs (LinkedIn's pages for logged-out visitors). AllJobs' terms allow use for your own job search but not copying its
  content without permission, so no AllJobs search is followed until you add one. The keyword dictionary has Hebrew forms for its keywords, so Hebrew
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
  Tick postings (the ticks stay over pages and filters) to send them all as a batch (**Batches**, under Applications).
  One already sent or in progress is left out, and named.
- **Job search setup**: the roles you're looking for (with titles in English and Hebrew suggested from the title dictionary; level words such as
  "Junior" are ignored when matching titles, since the level is a filter of its own (a title that states none gets it
  from the most years the posting asks for, in digits or in words: up to 2 is junior, 3 or 4 is mid), and a job title
  may have one more word inside: "Software Engineer" finds "Software Networking Engineer"; a Hebrew title is found
  however its gender ending is written: "תומך" finds "תומכ/ת" and "תומך.ת"), what to rule out (levels, work models,
  job types, a from–to range of years asked, languages), and the companies to follow with their board names (and, for
  reference, a link to each one's careers page). Until you save your own list, the feed follows about 125 companies
  hiring in Israel whose boards are public (`backend/feed/companies.json`). Keyword tags are found when postings are
  saved, so after a change to the keyword dictionary the scores catch up at the next fetch.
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
- **Settings**: resume defaults, the AI provider (Claude unless you choose another), how Send application works (Automatic or Review, whether the browser
  shows while applying, and how a failed application is repaired), rebuild, and the keyword dictionary, title dictionary and status rules as JSON.

The resumes are read from `reference material/` (not in the repo). [components/README.md](components/README.md)
documents every column, status, flag and provider option (Gemini, Groq, NVIDIA, Claude (Claude Code, `claude -p`)).

### On a phone

Start `scripts/serve-lan.sh` (at home) or `make serve-tunnel` (anywhere) and open the address it prints. On a screen
narrower than 768 px the same pages take a phone layout; a phone held sideways is usually wider and gets the PC one.

- The bar at the bottom has the feed, Jobs, Add a job, Applications (with how many wait for you) and More, which holds the
  other pages. It and the top bar slide away while you scroll down.
- Filters, tools and details open in drawers. Swipe one down, press Back or tap beside it to close it.
- On a job's page, tap a sentence to edit it: the resume above the drawer shows the change as you make it, and tapping
  another sentence switches to that one.
- Whatever opens a browser window (applying with the browser shown, signing in to a site, recording a macro) opens it on
  the computer that runs the app.

There is one app, not two: the shared components change shape. Build new screens from `PageHeader` (page title and
buttons), `DataTable` (lists), `Flyout` (a few controls behind a button) and `DetailDrawer` (one row's details), and they
work on both. For what only looks different on a phone use Tailwind's `max-md:`, and `usePhone()` only where it needs a
different component. `frontend/src/test-phone.tsx` makes a test see the phone layout.

## Layout

| Path | Contents |
|---|---|
| `tools/extract.py` | .docx / .pdf / .txt → paragraphs → sections |
| `tools/parts.py` | sections → typed, deduplicated parts with stable ids |
| `tools/keywords.py` | keyword dictionary loading and matching, keyword index |
| `tools/titles.py` | cleaning a posting's job title, title dictionary loading and matching |
| `tools/llm.py` | LLM clients (Gemini, Groq, NVIDIA, Claude (Claude Code, `claude -p`)), verdict cache, classification, rewrites, naming an unclear posting |
| `tools/status.py` | final status from verdict, profile, guards and overrides |
| `tools/build_components.py` | the parts build (`run_build`) and its command line |
| `tools/generate.py` | resume generator, hand changes (`apply_changes`), Markdown and .docx output |
| `tools/matching.py` | rank parts against a set of keywords |
| `tools/library.py` | parts added or replaced in the app, merged into every build |
| `tools/repository.py` | saved-resume records, suggestions for a new posting, retargeting |
| `tools/profile_edit.py` | profile validation |
| `themes/` | the built-in resume themes, one folder each: `theme.json` (name, margins, structure) and `theme.css` (the look) |
| `backend/` | Flask app: `db.py` schema, `store.py` all database access, `resumes.py` a job's resume, `themes.py` the resume themes, built-in and yours, `pdf.py` the PDF (the resume sheet printed by Chrome), `postings.py` reading postings, `feed/` the job feed (boards, pool, filters, scoring, search assistant), `apply/` auto-apply (field bank, answers, AI answers, the form's address, browser and fillers, `sites/` recipes per hiring system and recorded macros, `recorder.py`, the worker, `timing.py` the log of where the time goes, `healing.py` the repair of failed applications), `api/` routes, `cli.py` import/export, `migrations/` Alembic |
| `frontend/` | React + TypeScript (Vite, Tailwind, shadcn/ui): `components/` shared pieces, `features/` per-area parts, `pages/` |
| `tests/` | pytest suite with fake LLM clients; DB and API tests against a test database |
