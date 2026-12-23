# Auto-apply: posting → tailored resume → submitted application — design

Approved 2026-12-10. Implementation plan: `docs/superpowers/plans/2026-12-10-auto-apply.md`.
## Context

The app already finds postings (job feed), tracks jobs and tailors a resume per job, and records which saved version
was sent (`jobs.sent_version_id`, `sent_at`). Sending is still manual: download the file, open the company's form, type
the same details again, upload, submit, come back and mark it sent. The goal: **press Send application on a job and
move on to the next posting**. The app fills and submits the form itself, and stops for you only where you asked it
to or where it can't go on.

## Decided with you

- **Unknown questions:** the AI suggests an answer and that application waits for your approval. Approved answers go
  into the field bank, so the same question is filled on its own next time.
- **Finding:** you pick the posting (feed → Tailor resume → job page → Send application). Auto-picking from the feed
  comes later.
- **Review happens in the app**, from any device on the LAN: the answers, the resume, and a screenshot of the filled
  form. On approval the worker fills the form again and submits.
- **A switch, in Settings and per send:**
  - **Automatic:** submit unless something is new.
  - **Review:** stop before every submit.
- **Playwright**, plus macros you record with Playwright's recorder. LinkedIn is left out for now.

## Goals, non-goals, anti-goals

- **Goals:**
  - One click from the job page to a submitted application.
  - Built-in macros for the hiring systems your feed uses most:
    - Greenhouse: 45 of about 110 followed companies.
    - Comeet: 36.
    - Ashby: 13.
    - Lever: 2.
  - A field bank you can see and edit.
  - Recorded macros for every other site.
  - Each application logged with what was sent, plus screenshots.
- **Non-goals (v1):**
  - LinkedIn Easy Apply.
  - Picking postings automatically.
  - Reading email verification codes from Gmail: you type the code in the app.
  - Cover-letter files, unless a form requires one.
  - Several applications in parallel.
- **Anti-goals (a failure even if it works):**
  - An answer you never approved is submitted in Automatic mode.
  - A job is submitted twice.
  - Contact details or ID numbers are sent to an AI provider.
  - (Changed on 2026-12-23: the rule above holds for the form's questions. A failed application is diagnosed by Claude,
    which sees all of it, uncovered; see 2026-12-23-apply-diagnosis-design.md.)
  - Passwords are stored in recorded macros.
  - (Changed on 2026-12-16, replacing "Captchas are solved or bot checks are dodged by trickery": the browser now
    passes bot checks as a person's would, clicks captcha check boxes and solves picture puzzles with a vision model,
    and a person handles what it can't; see 2026-12-16-bot-checks-design.md.)

## Approaches considered

1. **Playwright worker in the app (chosen).** A background thread drives its own Chromium with a saved profile. It
   runs while you work on other things, and Playwright's recorder gives you macro recording for free.
2. **A browser extension in your Chrome** (the way Simplify works). It uses your real logins, but only fills a page
   you've opened yourself, so you can't move on while it works. Rejected.
3. **The hiring systems' application APIs** (Greenhouse, Lever, Ashby and Comeet all have one). They need each
   company's private key. Rejected.

## Design

### Flow of one application

`POST /api/jobs/<id>/apply` saves the resume shown now as a version. It uses the same `short` list as downloads, so
the page fit matches. It then queues the application. The file is rendered in **preparing**, once the upload field's
`accept` is known:

- PDF through `tools.generate.to_pdf`.
- .docx when PDF is unavailable or the field takes only .doc or .docx.
- Named with `backend.api.versions.download_stem`, for example `Lior_Masturov_CV_Backend_Dev_Aidoc.pdf`.

The application then moves through these states:

```
queued → preparing ─┬────────────────→ submitting ─┬→ submitted (job marked sent with that version)
                    └→ review ──approve──┘           ├→ unsure (clicked, no confirmation: Mark sent / Submit again)
                          (needs you)                └→ needs_you (captcha, email code, login, form changed)
any state before submitting → failed (error + screenshot; Retry) or cancelled
```

- **preparing**:
  - picks the recipe and the **apply URL** (next section);
  - opens the page and reads the form into a list of **questions** (label, type, required, options);
  - resolves an **answer** for each question;
  - if the application will stop for review, fills the form without submitting (a "dry fill") and takes a
    screenshot.
- **Stop rules:**
  - **Review mode:** every application stops at review.
  - **Automatic mode:** an application stops at review when any answer is not *known* (see Resolving answers), when a
    required answer is missing, or when the site's recipe isn't trusted yet.
- **review → approved**: you can edit any answer and choose, for each new one, **Save to bank** or **This job only**.
  On approval the worker opens the page again, fills it, and submits. No browser tab waits for you, and a restart
  loses nothing.
- **A sign-in is tried with the saved password first** (added 2026-12-23, in place of "the app never signs in for you";
  it still never makes an account):
  - Chrome's own password manager, in the app's browser, fills in the sign-in form. The app only presses its Sign in
    button (`signin.py`): it never reads, types or keeps the password, and Chrome fills it only on the site it was saved
    for.
  - Only a form with one password box, which Chrome filled in, and a button that says "sign in" and nothing else: never
    one that makes an account or could send an application. Never after Submit.
  - Once a run, since wrong passwords can lock an account. With no saved password, or a refused one, it becomes
    `needs_you` as before, and says which it was.
  - What is sent while signing in is left out of failure reports.
- **needs_you doesn't hold up the queue:**
  1. When a captcha, an email code or a login prompt appears, the worker saves a screenshot and a message, closes the
     tab, and moves on to the next application.
  2. In the app you press **I'm here: run it now**. That application goes to the front of the queue and runs again.
  3. This time the worker waits up to 10 minutes at the challenge for you: you solve the captcha in the visible
     window, or type the email code in the app.
- **After the submit click:**
  - The recipe's success check (a "thank you" text or URL) is followed by a screenshot. The application becomes
    `submitted`, and the job gets `sent_version_id`/`sent_at` through the existing mechanism.
  - With no confirmation and no form error, it becomes **`unsure`** (screenshot plus **Mark as sent** or **Submit
    again**, with a confirm step). It never retries a submit on its own.
- **Dry run** (an option on Send, and the way recipes are tested): everything except the final click. It ends in
  `filled` with a screenshot.
- **No double submits:** a job with a `submitted` or `unsure` application refuses a new one, and so does a job with
  an application still in progress.

### Where the form is (apply URL)

Today a job keeps only the posting link. For Comeet that is often the company's own page (`url_active_page`), and a
page with `gh_jid=` doesn't carry the Greenhouse board token. So the apply URL is looked up in this order:

1. **`jobs.apply_url`**, a new column. The feed parsers record the hiring system's form address in a new `apply_url`
   field:
   - Greenhouse: `absolute_url`.
   - Comeet: `url_comeet_hosted_page`.
   - Ashby: `jobUrl` + `/application`.
   - Lever: `hostedUrl` + `/apply`.

   **Tailor resume** passes it to `POST /jobs`. It can also be edited in the job's details panel ("Application
   form link").
2. **The feed pool:** a lookup of the job's links in `feed_postings` (`url` or `also_at`), which gives the source,
   board and posting id. From there the hosted form URL is built.
3. **The page itself:** fetch it and look for a known embed:
   - `boards.greenhouse.io/embed/job_board/js?for=<token>` together with `gh_jid`;
   - a Comeet iframe or script with the position UID.
4. **Otherwise:** the posting link itself, run with the generic recipe.

### Field bank

The field bank is a document `field_bank` in the `documents` table: a list of fields. Each field has:

- `key`
- `label`
- `aliases`: English and Hebrew wordings it has been matched to; these grow as you approve answers.
- `kind`: text, long_text, choice, yes_no, number, date or file.
- `value`
- `source`: `own`, or `profile:<path>`. A profile-linked value is read from the profile when used, so it never goes
  stale.
- `sensitive`: never sent to an AI.
- `confirmed`: whether you've checked the value. Seeded defaults start unconfirmed, profile-linked fields start
  confirmed, and any value you type or approve is confirmed.
- `questions`: past questions answered from this field, as exact normalized wording plus the option set, with the
  option that was approved. This is how a choice question you've approved once is filled on its own the next time.

**Seeded on first use:**

- **From profile basics:**
  - first, last, full and preferred name;
  - email and phone;
  - city and country;
  - LinkedIn, GitHub and website;
  - current title and company.
- **Common ATS and Israeli fields, empty until you fill them:**
  - ID number (ת.ז.) and date of birth;
  - years of experience and notice period;
  - salary expectation;
  - work authorization in Israel ("Yes") and needs sponsorship ("No");
  - willing to relocate and earliest start date;
  - "How did you hear about us";
  - English and Hebrew level, and military service;
  - the privacy-consent checkbox ("Yes");
  - US self-identification questions ("Decline to self-identify").
- **Special fields:**
  - `resume`: the rendered file.
  - `cover_letter`: AI-drafted text, used only when required, and always new.

The bank page shows which fields are still missing.

### Resolving answers

`backend/apply/answers.py` is pure and fully unit-tested. For each question it tries these in order:

1. A standard field name (Greenhouse's `first_name`, `email`, …).
2. The normalized label matching a bank field's label or an alias, in English or Hebrew.
3. Token-overlap similarity above a threshold.
4. **AI mapping:** the question label, type and options plus the bank's keys and labels go to the AI. **Values are
   never sent.** The AI returns a field key or "none".
5. **AI draft:**
   - For short answers, the AI writes from `tools.llm.verified_facts_sheet`.
   - For long free text ("Why us?"), it also gets the job title, company and posting text (public). Text is passed
     through `strip_contacts`.

Further rules:

- **Choice questions:** the bank value is matched to an option by normalizing it (yes/no/כן/לא/true). When that fails
  and the value isn't sensitive, the AI picks the option.
- **Provenance:** every answer records where it came from: `bank`, `profile`, `guessed` (token overlap),
  `ai_mapped`, `ai_option` (the AI picked the option), `ai_drafted`, `missing` (required, and nothing found) or `blank`
  (optional and unknown: left empty and listed in the review; no AI suggestion is filled in).
- **What counts as known, so Automatic can submit without you:** a *confirmed* field matched by a standard field name,
  an exact label or alias, or an exact past question (wording plus options). Every other answer is **new**:
  - guessed, AI-mapped, AI-picked or AI-drafted answers;
  - unconfirmed seeded defaults.

  Approving a new answer adds its wording as an alias or a past question, so it is known the next time.
- **LLM plumbing:** AI calls go through `tools.llm.call_json`, with the provider chosen in Settings (the `llm_provider`
  document; Claude when nothing is chosen). They are not cached, because each question belongs to one job. Nothing is
  filled in while the AI is asked, so it gets 45 s per try and at most one retry (Claude: none); after that its
  questions are left for you.

### Recipes (macros)

A recipe = how to match the site (host or URL pattern), how to reach the form (for example, click "Apply" or "הגש
מועמדות"), where the form lives (page or iframe), how to submit, and how to recognize success. All recipes share one
**form reader** and one set of **fillers**:

- **Form reader:** JavaScript evaluated in the page. It returns each visible control's label (label[for],
  aria-label/labelledby, placeholder or nearby text), type, required flag, options and a stable locator.
- **Fillers:** text, select, React-select comboboxes, radio and yes/no buttons, checkboxes, file uploads and dates.
  They use human-paced typing; there is no fingerprint spoofing.

Recipes are tried in this order:

1. **Recorded macros** (most specific) take precedence.
2. **Built-in recipes**, Python classes in `backend/apply/sites/`:
   - **Greenhouse:** `job-boards(.eu).greenhouse.io`, `boards.greenhouse.io`, and company pages carrying
     `gh_jid=` (resolved to the board URL). Questions come straight from the public API
     `boards-api.greenhouse.io/v1/boards/<board>/jobs/<id>?questions=true`, including the location and compliance
     questions. That call was checked live and returns every field name, type, required flag and option.
   - **Comeet:** the `comeet.com/jobs/...` hosted page. A company page embedding the Comeet iframe is resolved to
     `url_comeet_hosted_page`.
   - **Ashby:** `jobs.ashbyhq.com/<org>/<id>/application`.
   - **Lever:** `jobs.lever.co/<co>/<id>/apply`.
3. **The generic recipe**, for any other page: open it, click an apply button if one is found, read the form, fill
   it, and find the submit button by its text. It is never trusted: it always stops at review in Automatic mode.

A recipe becomes **trusted** for Automatic mode after its first approved submission, counted in the `recipes`
document.

### Recording macros

0. **Applications → Site macros → Sign in to a site** opens the app's browser on a URL so you can log in. Nothing is
   recorded, and the profile keeps the session. Do this before recording, so that recordings never contain a login.
1. **Applications → Site macros → Record** takes a URL and a name.
2. The server sends the worker a "release the browser" command. The worker finishes or sets aside its current step
   and closes the browser, because one profile can't be open twice.
3. The server runs `playwright codegen --target python --user-data-dir=<profile> -o <tmp>.py <url>`. The flags were
   checked against the installed Playwright. The output goes to a fresh 0700 temp folder.
4. When you close the recorder, the file is parsed with Python's `ast` and then deleted. **It is never executed.**
   - **Accepted actions:** `goto`, `click`, `dblclick`, `fill`, `press`, `check`, `uncheck`, `select_option` and
     `set_input_files`.
   - **Accepted on:** `get_by_*`, `locator`, `frame_locator`, `.content_frame`, `nth`, `first` and `filter` chains,
     with `with page.expect_popup() as …` for tabs the flow opens.
   - **Kept as waits:** `expect(...)` assertions.
   - Anything else is shown as unsupported.
5. Typed values that equal a bank value become `{{field_key}}`, and an uploaded file becomes `{{resume}}`. A fill
   whose locator names a password ("password", "סיסמה") is dropped, with a warning to use Sign in instead. Codegen
   can't tell a password field apart for certain, which is why step 0 exists.
6. An import review screen lists the steps. There you:
   - turn other literal values into bank fields or keep them as they are;
   - mark the submit step (the last click by default);
   - set the URL pattern the macro applies to.
7. The macro is saved as JSON steps in the `recipes` document and run by a step runner that uses the same fillers.
   **Test** runs it as a dry run on a job you pick.

### The worker and browser

`backend/apply/worker.py` runs one daemon thread that owns Playwright's sync API.

- **Start:** it starts lazily, like `backend.feed.data.start_refresh`, on Send or when the Applications page polls
  while work is waiting.
- **Talking to the worker:** Playwright's sync API belongs to that thread. Requests (cancel, email code, I'm here,
  release the browser for recording) arrive on waitress threads. They go into a `queue.Queue`, which the worker
  checks between steps and while it waits.
- **Claiming work:** the worker claims work with `UPDATE … SKIP LOCKED` and keeps `applications.heartbeat_at` fresh
  while it runs. When it starts, it repairs rows whose heartbeat is stale (older than 2 minutes), for example after a
  `make dev` reload killed a run:
  - `preparing` goes back to `queued`;
  - `submitting` becomes `unsure`, never submitted again.
- **Locked browser profile:** if another copy of the app already holds the browser profile, Chromium refuses to start.
  The application goes back to `queued` with "another copy of the app is using the browser".
- **Browser:**
  - `launch_persistent_context` on `~/.local/share/resume-builder/browser`, which is outside the repo (`APPLY_BROWSER_DIR`
    overrides it).
  - Visible by default. **Show the browser while applying** in Settings can turn that off; when hidden, a captcha
    makes the application `needs_you`, and I'm here runs it with the window shown.
  - The app runs in your desktop session. If no display is found (for example, started over SSH), the browser runs
    hidden and Record and Sign in say they need the desktop.
  - A window that won't open (a locked desktop) takes 15 s to find out. It is then remembered until the browser closes:
    later runs go straight to hidden, except the ones you watch (I'm here).
- **One at a time:** one application at a time, with short pauses between them.
- **Where the time goes:** `timing.py` logs each step's seconds, and what a whole run spent them on, to
  `~/.local/share/resume-builder/logs/apply.log` (`APPLY_LOG_DIR` overrides the folder). "other" in a run's last line is
  time no step accounts for. The log never holds questions, answers or an error's text from the page.

### Data (an Alembic migration)

- **`applications`:**
  - `id`
  - `job_id` → jobs, cascade
  - `version_id` → resume_versions
  - `status`, `mode` (auto|review), `dry_run`
  - `recipe` (key) and `apply_url`
  - `questions` JSONB and `answers` JSONB (with provenance, approval and save choice)
  - `needs` (what you must do), `error`
  - `created_at`, `updated_at`, `submitted_at`, `heartbeat_at`
- **`jobs.apply_url`:** the address of the application form, `''` when unknown.
- **The feed's `Job` dataclass** gains `apply_url`. `job_from_dict` already ignores missing fields, so older pools
  load fine.
- **`application_events`:** `id`, `application_id` → cascade, `at`, `kind`, `message`, and `shot` (bytea PNG, may be
  empty). This is the log and the screenshots.
- **Documents:**
  - `field_bank`
  - `recipes`: recorded macros, plus the approved-submission count per recipe.
  - `apply_settings`: `{mode: "auto"|"review", show_browser: true}`.
- `store.py` gets the matching functions. `export-files` leaves out `field_bank`, `recipes` and applications. They
  hold personal data (ID number, date of birth, values typed into macros), and export folders such as `components/`
  live in a public repo. They stay in the database volume.

### API (`backend/api/applications.py`)

- **Applications:**
  - `POST /jobs/<id>/apply {short, mode?, dry_run?}`
  - `GET /applications` and `GET /applications/<id>`; the latter returns the events without image bytes.
  - `GET /applications/<id>/events/<eid>/shot`
  - `PUT /applications/<id>/answers`
  - `POST /applications/<id>/approve | cancel | retry | here | input {code} | mark-sent | submit-again`
- **Sign in:** `POST /recipes/sign-in {url}`.
- **Field bank:** `GET` and `PUT /field-bank`.
- **Settings:** `GET` and `PUT /apply/settings`.
- **Recipes:**
  - `GET /recipes`
  - `POST /recipes/record` and `GET /recipes/record/<id>`
  - `POST /recipes` and `DELETE /recipes/<key>`
  - `POST /recipes/<key>/test {job_id}`
- The jobs list gains each job's latest application status.

### Screens

- **Job page header:** a **Send application** button next to the downloads.
  - Its menu holds Automatic/Review (from Settings) and **Dry run**.
  - A status chip shows Queued, Filling…, Needs you or Sent ✓, with a link to the application.
  - The jobs list shows the same chip.
- **Applications** is a new nav item with a needs-you count badge. It has three tabs:
  - **Queue**: the application list, in the groups Needs you, In progress, Sent and Failed. Each application opens a
    review panel:
    - answers with provenance badges, editable, with Save to bank or This job only for each new answer;
    - the resume version;
    - the screenshot and the event log;
    - Approve & send, Cancel, Retry, and Enter code.
  - **Field bank**: an editable table showing kind, aliases, the sensitive flag, the profile link, and a "missing"
    filter.
  - **Site macros**: built-in and recorded recipes with their trusted state, plus Record, Test and Delete.
- **Settings:** the Automatic/Review switch and Show the browser while applying.

It reuses the existing building blocks (`DataTable`, `DetailDrawer`, `StatusBadge`, `Segmented`, `PageHeader`,
`ConfirmDialog`) and the `api`/`hooks` client.

## My calls (correct any)

- **Posting text goes to the AI** only when drafting long free-text answers. Contact details and sensitive bank values
  are never sent.
- **Optional unknown questions are left blank** and listed in the review; they don't force a stop.
- **Approving means filling the form again**, rather than keeping a tab open while you decide.
- **The resume goes as PDF**, falling back to .docx.
- **Sending starts from the job page.** One-click apply from a feed card can come later.
- **The browser profile lives outside the repo** and is never exported.
- **Seeded defaults** ("authorized to work in Israel: Yes", "needs sponsorship: No", privacy consent, self-ID, "How
  did you hear") **are new until you confirm them once** on the Field bank tab. Until then, Automatic stops on them.
- **A captcha or code pause doesn't block the queue.** The tab is closed, and **I'm here: run it now** reruns that
  application while you watch.
- **A submit click with no confirmation becomes `unsure`, never retried on its own.** You choose Mark as sent or
  Submit again.
- **The field bank and macros aren't exported to files** (personal data, public repo).

## Gaps you'll fill (I'll ask during the build)

1. Values for the empty bank fields: ID number, salary expectation, notice period, and so on.
2. Sign in once to AllJobs, Drushim and GotFriends in the app's browser, and record their "send CV" macros. Do the same
   for any company careers site you want covered.
3. The first real submission on each built-in site, on a job you actually want. That submission is what makes the site
   trusted.
4. A look at the Hebrew labels on a few Comeet forms, so the aliases cover them.

## Implementation phases (critical files)

1. **Spec, data and store:**
   - the Alembic migration in `backend/migrations/versions/` (the `applications` and `application_events` tables,
     plus `jobs.apply_url`);
   - the tables in `backend/db.py`;
   - functions in `backend/store.py`;
   - `apply_url` in `backend/feed/pool.py` `Job` and in the parsers in `backend/feed/boards.py`;
   - `POST /jobs` accepts `apply_url`, and `frontend/src/features/feed/FeedCard.tsx` passes it;
   - the apply-URL resolver.
2. **Field bank:**
   - `backend/apply/bank.py` (seed from profile basics, read values with profile links resolved);
   - routes, and the Field bank tab.
3. **Answers:** `backend/apply/answers.py` (resolution and AI mapping and drafting through `tools/llm.py`
   `call_json`, `verified_facts_sheet` and `strip_contacts`), tested with `tests/fake_llm.py`.
4. **Browser layer:**
   - `backend/apply/browser.py` (persistent context, form reader JS, fillers);
   - `backend/apply/worker.py` (queue and states);
   - the generic recipe;
   - dry run end to end.
5. **Built-in recipes:** `backend/apply/sites/{greenhouse,comeet,ashby,lever}.py`. Greenhouse reuses
   `backend/feed/boards.py` `http_get`. Each one is checked with live dry runs on real postings; nothing is submitted.
6. **Review, submit and track:**
   - `backend/api/applications.py`;
   - mark sent through `store.update_job`;
   - the Send button in `frontend/src/pages/JobPage.tsx`;
   - the Applications page in `frontend/src/pages/ApplicationsPage.tsx`, built from `frontend/src/features/apply/*`;
   - the route in `frontend/src/main.tsx`;
   - the Settings switch in `frontend/src/pages/SettingsPage.tsx`.
7. **Recording:** `backend/apply/recorder.py` (codegen subprocess, `ast` parser, step runner) and the import review
   screen.
8. **Docs and dependencies:**
   - README sections;
   - `playwright` in `tools/requirements.txt`, plus `playwright install chromium` in Setup.

## Verification

- **pytest (`make test`):**
  - `answers.py`: the matching order, Hebrew aliases, options, provenance, sensitive values never in AI prompts
    (assert on the fake client's received text).
  - Bank seeding.
  - Codegen parser, with recorded fixtures (accepted and unsupported calls, password steps dropped, value-to-field
    replacement).
  - Recipe URL matching.
  - Worker state transitions with a fake browser:
    - the stop rules in both modes, with unconfirmed defaults counting as new;
    - no double submit, and `unsure` after a click without confirmation;
    - stale-heartbeat repair (`submitting` → `unsure`);
    - needs_you not blocking the queue.
  - The apply-URL resolver: feed lookup, the Greenhouse `gh_jid` embed, the Comeet embed.
  - The API routes.
- **Browser tests:** marked `browser`, and skipped when Chromium is missing. Each recipe fills a saved copy of a real
  Greenhouse, Comeet, Ashby or Lever form served locally, and the test checks the filled values and the submit
  request (intercepted).
- **Live dry runs:** on 2–3 current postings per built-in site from your feed, with screenshots reviewed. Never
  submitted.
- **End to end with you:** Send application on one real job in Review mode, approve it, see the confirmation
  screenshot, and see the job marked sent.
- Frontend: `npm --prefix frontend test -- --run` and the build.
