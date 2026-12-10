# Auto-apply Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Press **Send application** on a job: the app tailors nothing more, renders the resume, fills the company's
application form with Playwright from a field bank, stops for review when something is new (or always, in Review
mode), submits, and marks the job sent.

**Architecture:** A new `backend/apply/` package. Pure parts (field bank, answer resolution, apply-URL resolver,
codegen parser) are unit-tested without a browser. A runner drives one application through its states against a
`Driver`/`Session` protocol, so it is tested with a fake browser. The real driver wraps Playwright's sync API on one
worker thread. Recipes (built-in per hiring system, recorded macros, a generic fallback) plug into the driver. The
React app gets a Send button, an Applications page (queue + review, field bank, site macros) and a Settings section.

**Tech Stack:** Python 3.14, Flask, SQLAlchemy Core, Postgres 18, Alembic, Playwright for Python (new), React 19 +
TypeScript, TanStack Query, shadcn/ui, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-10-auto-apply-design.md` (read it first; this plan argues from it).

## Global Constraints

- Work in a git worktree on a new branch `auto-apply` from `main`'s HEAD (superpowers:using-git-worktrees). The main
  checkout holds uncommitted profile-redesign work: never stage, commit or revert it. Symlink `.venv` and
  `frontend/node_modules` from the main checkout into the worktree.
- Python: `.venv/bin/python`; backend tests `.venv/bin/python -m pytest -q`; DB tests need `make db` (Postgres on
  `127.0.0.1:5433`, test DB `resume_builder_test`). Frontend: `npm --prefix frontend test -- --run` and
  `npm --prefix frontend run build`.
- One new dependency only: `playwright` (Python), browsers via `.venv/bin/playwright install chromium`. No new npm
  packages.
- Browser profile folder: `~/.local/share/resume-builder/browser`; env `APPLY_BROWSER_DIR` overrides. Never in the repo.
- Env `APPLY_WORKER=0` disables the worker thread (tests set it autouse in `tests/conftest.py`).
- Never sent to an AI: values of `sensitive` bank fields; the profile's name, email, phone and profile links (pass all
  AI text through `tools.llm.strip_contacts`).
- Never submit twice; never repeat a submit click on its own; never solve or bypass a captcha.
- `field_bank`, `recipes`, `apply_settings` and applications are not written by `export-files`.
- Timings: stale heartbeat `2 min`; heartbeat every `30 s`; challenge wait `10 min` (600 s); pause between
  applications `3–8 s`; typing delay `20–60 ms` per character; pause between fields `150–400 ms`.
- UI copy (exact): "Send application", "Automatic: send unless something is new", "Review: stop before every send",
  "Dry run (fill, don't send)", "Approve & send", "I'm here: run it now", "Mark as sent", "Submit again", "Retry",
  "Cancel", "Save to bank", "This job only", "Show the browser while applying", "Application form link".
- Code design (`~/.claude/CLAUDE.md`): one clear job per module/component, shared building blocks, no speculative
  options. Follow existing patterns (`store.py` for all SQL, `ApiError`/`body`/`found`/`text_field` in routes,
  `api`/hooks/`DataTable`/`DetailDrawer`/`PageHeader` in the frontend).
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **The form changed between review and submit** (a new required question, an option renamed): the application
   must go back to review, never submit with a missing or guessed answer. Test in Task 9.
2. **Hebrew forms** (RTL labels, `כן`/`לא` options, `דוא״ל`-style punctuation, an asterisk before the label): they must
   resolve to the same bank fields as English ones. Test in Task 4.
3. **The AI provider is not set up or fails mid-run:** unmatched questions become `missing`, the application stops at
   review with a message naming the AI problem; never fails silently, never submits. Test in Task 9.
4. **The job or its saved resume version is deleted while the application waits:** the worker marks it failed with a
   clear message and moves on (no crash loop). Test in Task 9.
5. **Send pressed twice** (double click, two devices): exactly one active application; the second call gets 409.
   Test in Task 1 (store) and Task 11 (API).

## Shared shapes (defined in `backend/apply/model.py`, Task 1)

```python
STATUSES = ("queued", "preparing", "review", "approved", "submitting", "submitted", "unsure", "needs_you",
            "filled", "failed", "cancelled")
ACTIVE = ("queued", "preparing", "review", "approved", "submitting", "needs_you")  # at most one per job
SENT = ("submitted", "unsure")                                                       # blocks a real (not dry) send
KINDS = ("text", "long_text", "number", "date", "choice", "multi_choice", "yes_no", "checkbox", "file")
PROVENANCE = ("bank", "profile", "file", "guessed", "ai_mapped", "ai_option", "ai_drafted", "missing", "blank")
WAITING = ("", "code", "captcha", "login")
```

- **Question** (dict): `{"id": str, "label": str, "kind": KIND, "required": bool, "options": [str], "name": str,
  "accept": str, "locator": str}`. `id` is stable across page loads (control name/id, else `slug(label)#n`);
  `locator` is a CSS selector valid in the frame that was read (the reader tags controls with `data-rb-q="<id>"`).
- **Answer** (dict): `{"qid": str, "value": str | list[str], "field": str, "source": PROVENANCE, "known": bool,
  "save": "" | "bank" | "job"}`. A file answer's value is the placeholder `"{{resume}}"`.
- **Field** (dict): `{"key": str, "label": str, "aliases": [str], "kind": KIND, "value": str, "source": "own" |
  "profile:<name>", "sensitive": bool, "confirmed": bool, "questions": [{"text": str, "options": [str],
  "value": str}]}` (`questions[].text`/`options` are `normalize`d).
- **Recipes document** `recipes`: `{"recorded": [{"key": "recorded:<slug>", "name": str, "pattern": str,
  "steps": [Step], "submit_step": int, "created_at": iso}], "trusted": {recipe_key: int}}`.
- **Step** (dict): `{"action": "goto"|"click"|"dblclick"|"fill"|"press"|"check"|"uncheck"|"select"|"upload"|"wait"|
  "popup", "frames": [str], "target": {"by": "role"|"label"|"text"|"placeholder"|"test_id"|"css", "value": str,
  "name": str, "exact": bool, "nth": int | None}, "value": str}`; `value` may contain `{{field_key}}`.
- **Apply settings** document `apply_settings`: `{"mode": "auto" | "review", "show_browser": bool}`; `model.DEFAULT_SETTINGS =
  {"mode": "auto", "show_browser": True}` and `model.settings() -> dict` (the document merged over the default).

## File structure

| File | Responsibility |
|---|---|
| `backend/apply/model.py` | the constants above, `slug(text)` |
| `backend/apply/bank.py` | seed, load, save/validate, resolve values, learn from approvals |
| `backend/apply/answers.py` | `normalize`, deterministic resolution, `match_option` |
| `backend/apply/ai.py` | AI mapping, option picking, drafting (privacy-filtered) |
| `backend/apply/locate.py` | where the application form is (apply URL) |
| `backend/apply/files.py` | the resume file to upload |
| `backend/apply/browser.py` | persistent Chromium, form reader JS, fillers, challenge and outcome detection |
| `backend/apply/sites/__init__.py` | `Recipe` base, registry, trust |
| `backend/apply/sites/{generic,greenhouse,comeet,ashby,lever,recorded}.py` | one recipe each |
| `backend/apply/runner.py` | one application through its states (`Driver`/`Session` protocols) |
| `backend/apply/driver.py` | the Playwright `Driver`/`Session` |
| `backend/apply/worker.py` | the thread, commands, claim/heartbeat/repair |
| `backend/apply/recorder.py` | codegen and sign-in subprocesses, `ast` parser, value binding |
| `backend/api/applications.py` | all routes of this feature |
| `frontend/src/lib/apply.ts` | labels, buckets, approval payloads (pure, tested) |
| `frontend/src/features/apply/*` | `SendButton`, `ApplicationChip`, `QueueTab`, `ReviewPanel`, `AnswerRow`, `FieldBankTab`, `MacrosTab`, `RecordDialog` |
| `frontend/src/pages/ApplicationsPage.tsx` | the three tabs |

---

### Task 1: Branch, dependency and data layer

**Files:**
- Create: `backend/apply/__init__.py`, `backend/apply/model.py`,
  `backend/migrations/versions/20261210_a7c3e1f04b25_applications.py`, `tests/test_apply_store.py`
- Modify: `backend/db.py`, `backend/store.py`, `tools/requirements.txt`, `tests/conftest.py`, `pytest.ini`
- Copy into the worktree and commit: `docs/superpowers/specs/2026-12-10-auto-apply-design.md`,
  `docs/superpowers/plans/2026-12-10-auto-apply.md` (written in the main checkout, untracked there; delete them from
  the main checkout after copying)

**Interfaces:**
- Produces (`backend/store.py`):
  - `class ApplicationActive(Exception)` with `.app_id: int` and `.sent: bool` (True when blocked by a SENT one).
  - `create_application(job_id: int, version_id: int, *, mode: str, dry_run: bool, recipe: str = "") -> dict`
  - `get_application(app_id: int) -> dict | None` (all columns + `job_title`, `company`)
  - `list_applications() -> list[dict]` (newest first; all columns except `questions`/`answers`, + `job_title`,
    `company`)
  - `update_application(app_id: int, **fields) -> None` (only `APP_FIELDS`; always sets `updated_at`)
  - `claim_application() -> dict | None`
  - `heartbeat(app_id: int) -> None`
  - `repair_stale(max_age: dt.timedelta) -> int`
  - `add_event(app_id: int, kind: str, message: str, shot: bytes | None = None) -> int`
  - `list_events(app_id: int) -> list[dict]` (`id, at, kind, message, has_shot`; no bytes)
  - `event_shot(app_id: int, event_id: int) -> bytes | None`
  - `get_job` and `list_jobs` rows gain `apply_url` and `application: {"id", "status"} | None` (latest by id).
  - `JOB_FIELDS` gains `"apply_url"`.

- [ ] **Step 1: Worktree, docs, dependency.** Create the worktree and branch, symlink `.venv` and
  `frontend/node_modules`, copy the spec and plan in, add `playwright` to `tools/requirements.txt` (under `# web
  app`), run `.venv/bin/pip install playwright && .venv/bin/playwright install chromium`. Expected:
  `.venv/bin/python -c "import playwright"` exits 0.

- [ ] **Step 2: Write the failing tests** in `tests/test_apply_store.py` (`pytestmark = pytest.mark.usefixtures("db")`;
  helper `_job_and_version()` = `store.create_job(title="Dev", company="Acme")` +
  `store.save_version(job_id, {"id": "c1", "title": "Dev", "posting": "", "posting_keywords": [], "resume": {}})`):

```python
def test_create_and_get_application():
    job_id, version_id = _job_and_version()
    app = store.create_application(job_id, version_id, mode="auto", dry_run=False)
    assert (app["status"], app["mode"], app["dry_run"], app["attended"]) == ("queued", "auto", False, False)
    got = store.get_application(app["id"])
    assert got["job_title"] == "Dev" and got["company"] == "Acme" and got["questions"] == []

def test_one_active_application_per_job():
    job_id, v = _job_and_version()
    first = store.create_application(job_id, v, mode="auto", dry_run=False)
    with pytest.raises(store.ApplicationActive) as e:
        store.create_application(job_id, v, mode="auto", dry_run=True)
    assert e.value.app_id == first["id"] and not e.value.sent
    store.update_application(first["id"], status="submitted")
    with pytest.raises(store.ApplicationActive) as e:
        store.create_application(job_id, v, mode="review", dry_run=False)
    assert e.value.sent
    assert store.create_application(job_id, v, mode="auto", dry_run=True)["dry_run"] is True

def test_claim_order_and_states():
    # a queued, b approved, c queued + attended  ->  c (preparing), b (submitting), a (preparing), then None
    ...
    assert [(x["id"], x["status"]) for x in claims] == [(c, "preparing"), (b, "submitting"), (a, "preparing")]
    assert store.claim_application() is None
    assert store.get_application(c)["heartbeat_at"] is not None

def test_repair_stale():
    # preparing + heartbeat 5 min ago -> queued; submitting + 5 min ago -> unsure; preparing + fresh -> untouched
    assert store.repair_stale(dt.timedelta(minutes=2)) == 2
    assert [store.get_application(i)["status"] for i in (p, s, fresh)] == ["queued", "unsure", "preparing"]

def test_events_and_shots():
    eid = store.add_event(app_id, "filled", "Filled the form", shot=b"\x89PNG")
    [ev] = store.list_events(app_id)
    assert ev["has_shot"] is True and "shot" not in ev
    assert store.event_shot(app_id, eid) == b"\x89PNG" and store.event_shot(other_app_id, eid) is None

def test_jobs_carry_apply_url_and_latest_application():
    store.update_job(job_id, apply_url="https://jobs.lever.co/acme/1/apply")
    [row] = store.list_jobs()
    assert row["apply_url"].endswith("/apply") and row["application"] == {"id": app_id, "status": "queued"}
    assert store.get_job(job_id)["application"]["status"] == "queued"

def test_clear_all_and_export_leave_no_apply_data(tmp_path):
    store.put_doc("field_bank", [{"key": "id_number"}])
    cli.export_files(tmp_path, echo=lambda *_: None)
    assert not list(tmp_path.rglob("*field_bank*")) and not list(tmp_path.rglob("*recipes*"))
    store.clear_all()
    assert store.list_applications() == []
```

- [ ] **Step 3: Run them to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_store.py -q`.
  Expected: FAIL (`AttributeError: module 'backend.store' has no attribute 'create_application'`).

- [ ] **Step 4: Schema.** In `backend/db.py` add `jobs.apply_url` (`Text`, not null, `server_default=""`) and:
  - `applications`: `id` PK; `job_id` → `jobs.id` `ondelete="CASCADE"`, not null, indexed; `version_id` →
    `resume_versions.id` `ondelete="SET NULL"`; `status` (default `'queued'`), `mode` (default `'auto'`), `recipe`,
    `apply_url`, `needs`, `waiting_for`, `error` (Text, not null, default `''`); `dry_run`, `attended` (Boolean, not
    null, default false); `questions`, `answers` (JSONB, not null, default `'[]'`); `created_at`, `updated_at` (`_now`);
    `submitted_at`, `heartbeat_at` (nullable timestamptz).
  - `Index("ix_applications_one_active", applications.c.job_id, unique=True,
    postgresql_where=applications.c.status.in_(ACTIVE))`.
  - `application_events`: `id` PK; `application_id` → `applications.id` CASCADE, indexed; `at` (`_now`); `kind`,
    `message` (Text); `shot` (`LargeBinary`, nullable).

  Write the Alembic migration `a7c3e1f04b25` (down_revision `8d1f4a6b2e90`) creating the same; recreate the test DB
  schema once: `docker exec resume-builder-db psql -U resume -d resume_builder_test -c "DROP SCHEMA public CASCADE;
  CREATE SCHEMA public;"` (conftest's `create_all` rebuilds it), and run `make db` for the dev database.

- [ ] **Step 5: Store functions.** Implement the Interfaces above in `backend/store.py`. Notes:
  - `create_application`: in one transaction, refuse when the job has an `ACTIVE` application, or (not `dry_run`) a
    `SENT` one; also catch `IntegrityError` from the partial unique index → `ApplicationActive` (two clicks at once).
  - `claim_application`: `SELECT … WHERE status IN ('queued','approved') ORDER BY attended DESC, (status='approved')
    DESC, id LIMIT 1 FOR UPDATE SKIP LOCKED`, then set `queued→preparing` / `approved→submitting`, `heartbeat_at=now()`.
  - `repair_stale`: rows in `preparing`/`submitting` with `heartbeat_at < now() - max_age`: `preparing→queued`,
    `submitting→unsure` (`needs="The app stopped while sending. Check whether it was sent."`).
  - Add both tables to `ALL_TABLES` before `jobs` (events first). `APP_FIELDS` = every `applications` column except
    `id`, `job_id`, `created_at`.
  - `backend/apply/model.py`: the Shared shapes constants and `slug(text: str) -> str` (lowercase ASCII/Hebrew
    letters and digits joined by `_`).
  - `tests/conftest.py`: autouse fixture `monkeypatch.setenv("APPLY_WORKER", "0")`. `pytest.ini`: `markers = browser:
    needs Playwright's Chromium`.

- [ ] **Step 6: Run the tests.** Run: `.venv/bin/python -m pytest -q`. Expected: all pass (existing suites too).

- [ ] **Step 7: Commit** the docs, `backend/apply/`, migration, `db.py`, `store.py`, requirements, conftest,
  `pytest.ini`, test file: `git commit -m "Auto-apply: applications tables, store functions and spec"`.

---

### Task 2: The application form link travels from the feed to the job

**Files:**
- Modify: `backend/feed/pool.py` (`Job.apply_url: str = ""`), `backend/feed/boards.py` (`parse_greenhouse`,
  `parse_lever`, `parse_ashby`, `parse_comeet`), `backend/api/jobs.py` (`create_job`, `update_one`),
  `frontend/src/api/types.ts` (`FeedJob.apply_url`, `Job.apply_url`), `frontend/src/features/feed/FeedCard.tsx`
  (`useTailor` sends `apply_url: job.apply_url`)
- Test: `tests/test_feed.py`, `tests/test_apply_api.py` (new)

**Interfaces:**
- Consumes: `store.JOB_FIELDS` with `apply_url` (Task 1).
- Produces: `POST /api/jobs` and `PATCH /api/jobs/<id>` accept `apply_url` (`""` or an `http(s)://` URL; anything
  else → 400 `"The application form link must start with http:// or https://."`). Feed postings carry `apply_url`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_feed.py` (next to the existing parser tests, same sample style):
    `test_parsers_record_apply_url`: Greenhouse `apply_url == absolute_url`; Lever `hostedUrl + "/apply"`; Ashby
    `applyUrl` when present else `jobUrl + "/application"`; Comeet with both URLs: `url == url_active_page` and
    `apply_url == url_comeet_hosted_page`.
  - `tests/test_apply_api.py` (reuse the `client` fixture: `from tests.test_api import client, _job  # noqa: F401`):
    `test_job_apply_url_set_and_validated`: POST with `apply_url` → `view["job"]["apply_url"]` equals it; PATCH
    `{"apply_url": "ftp://x"}` → 400; PATCH `{"apply_url": ""}` → 200 and `""`.
- [ ] **Step 2: Run them to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_feed.py
  tests/test_apply_api.py -q`. Expected: FAIL (`unexpected keyword argument 'apply_url'` / KeyError).
- [ ] **Step 3: Implement** the field, the four parsers, the two routes (a `_apply_url(data)` helper in `jobs.py`),
  the TypeScript fields and the Tailor call.
- [ ] **Step 4: Run tests and the frontend build.** Run: `.venv/bin/python -m pytest -q && npm --prefix frontend run
  build`. Expected: pass, build succeeds.
- [ ] **Step 5: Commit:** `"Job feed: keep the application form link and pass it to the job"`.

---

### Task 3: Field bank

**Files:**
- Create: `backend/apply/bank.py`, `backend/api/applications.py` (field-bank routes only for now),
  `tests/test_apply_bank.py`
- Modify: `backend/api/__init__.py` (add `applications` to the module import list at the bottom)

**Interfaces:**
- Produces (`backend/apply/bank.py`):
  - `SEED: list[dict]` (the table below), `SPECIAL = ("resume", "cover_letter")`
  - `seed(profile: dict) -> list[dict]` (adds `confirmed = source.startswith("profile:")`, `questions = []`)
  - `load() -> list[dict]` (the `field_bank` document; seeds and saves it on first use)
  - `clean(raw) -> list[dict]` (raises `ValueError` with a user-facing message: keys unique and `^[a-z0-9_]+$`, kind
    in `KINDS`, aliases a list of strings, special fields present)
  - `save(fields: list[dict]) -> list[dict]` (`clean` + `store.put_doc`)
  - `value_of(field: dict, profile: dict) -> str`
  - `views(fields: list[dict], profile: dict) -> list[dict]` (each field + `resolved: str`, `missing: bool`)
  - `learn(fields: list[dict], question: dict, answer: dict) -> list[dict]` (returns a new list)
- Produces (routes): `GET /api/field-bank` → `{"fields": views}`; `PUT /api/field-bank {"fields": [...]}` → same, 400 on
  `ValueError`.

Profile sources (`value_of`): `basics.name`, `basics.name#first` (first word), `basics.name#last` (the rest),
`basics.email`, `basics.phone`, `basics.url`, `basics.location.city`, `profiles.LinkedIn` / `profiles.GitHub` (the
`url` of `basics.profiles[]` with that `network`), `work.current.position` / `work.current.name` (the first `work`
entry with no `endDate`, else the first). `own` → `field["value"]`. Unknown → `""`.

**Seed (exact):**

| key | label | aliases (beyond the label) | kind | value | source | sensitive |
|---|---|---|---|---|---|---|
| first_name | First name | given name; שם פרטי | text | | profile:basics.name#first | yes |
| last_name | Last name | family name; surname; שם משפחה | text | | profile:basics.name#last | yes |
| full_name | Full name | name; your name; שם מלא; שם | text | | profile:basics.name | yes |
| preferred_name | Preferred first name | preferred name | text | | profile:basics.name#first | yes |
| email | Email | email address; e-mail; דוא"ל; דואר אלקטרוני; אימייל; מייל | text | | profile:basics.email | yes |
| phone | Phone | phone number; mobile; mobile phone; טלפון; נייד; מספר טלפון; טלפון נייד | text | | profile:basics.phone | yes |
| city | City | location; current location; where are you located; עיר; עיר מגורים; מקום מגורים | text | | profile:basics.location.city | no |
| country | Country | country of residence; מדינה | text | Israel | own | no |
| linkedin | LinkedIn profile | linkedin; linkedin url; לינקדאין; פרופיל לינקדאין | text | | profile:profiles.LinkedIn | yes |
| github | GitHub | github profile; github url | text | | profile:profiles.GitHub | yes |
| website | Website | portfolio; personal website; other website; אתר | text | | profile:basics.url | yes |
| current_title | Current title | current job title; תפקיד נוכחי | text | | profile:work.current.position | no |
| current_company | Current company | current employer; חברה נוכחית; מעסיק נוכחי | text | | profile:work.current.name | no |
| id_number | ID number | national id; teudat zehut; תעודת זהות; ת.ז.; מספר ת.ז | text | | own | yes |
| date_of_birth | Date of birth | birth date; תאריך לידה | date | | own | yes |
| years_experience | Years of experience | how many years of experience do you have; שנות ניסיון | number | | own | no |
| notice_period | Notice period | when can you start; availability; זמינות; הודעה מוקדמת | text | | own | no |
| salary_expectation | Salary expectation | salary expectations; expected salary; desired salary; ציפיות שכר | text | | own | yes |
| start_date | Earliest start date | start date; מועד תחילת עבודה | text | | own | no |
| work_authorization | Authorized to work in Israel | are you legally authorized to work in israel; work authorization; authorized to work; היתר עבודה | yes_no | Yes | own | no |
| sponsorship | Requires visa sponsorship | will you now or in the future require sponsorship; visa sponsorship; require sponsorship; do you require visa sponsorship | yes_no | No | own | no |
| relocate | Willing to relocate | are you willing to relocate; relocation | yes_no | | own | no |
| how_heard | How did you hear about us | how did you hear about this job; source; איך שמעת עלינו; כיצד הגעת אלינו | text | Company website | own | no |
| english_level | English level | english proficiency; level of english; רמת אנגלית | choice | | own | no |
| hebrew_level | Hebrew level | hebrew proficiency; רמת עברית | choice | | own | no |
| military_service | Military service | army service; שירות צבאי | text | | own | no |
| privacy_consent | Privacy consent | i agree; i consent; privacy policy; i have read and agree; אני מסכים; אני מסכימה; אני מאשר; אני מאשרת | yes_no | Yes | own | no |
| gender | Gender | מגדר | choice | Decline to self-identify | own | yes |
| race | Race / ethnicity | race; ethnicity; are you hispanic/latino | choice | Decline to self-identify | own | yes |
| veteran | Veteran status | protected veteran | choice | I don't wish to answer | own | yes |
| disability | Disability status | disability | choice | I don't want to answer | own | yes |
| resume | Resume/CV | resume; cv; קורות חיים; קו"ח | file | | own | no |
| cover_letter | Cover letter | מכתב מקדים; מכתב פנייה | long_text | | own | no |

`learn` rules: with `answer["save"] == "bank"`: if `answer["field"]` names a field → set its `value` to the answer
(unless profile-linked), `confirmed = True`, add `normalize(question["label"])` to `aliases` when it isn't the label
or an alias already, and for choice/yes_no questions append `{"text", "options", "value"}` to `questions` (replacing
an entry with the same text and options); with no field → add a new own field: `key = slug(label)` (suffix `_2`, `_3`
on clashes), the question's label and kind, the value, `confirmed = True`, `sensitive = False`, and the `questions`
entry for choices. `save == "job"` or `""` → unchanged.

- [ ] **Step 1: Write the failing tests** (`tests/test_apply_bank.py`; `normalize` comes in Task 4, so `learn` tests
  compare against `answers.normalize` imported lazily or the literal normalized text):

```python
def test_seed_reads_profile_and_marks_confirmed():
    profile = {"basics": {"name": "Dana Levi Cohen", "email": "d@x.io", "phone": "050-1234567",
               "location": {"city": "Haifa"}, "profiles": [{"network": "LinkedIn", "url": "https://linkedin.com/in/d"}]},
               "work": [{"name": "Old", "position": "QA", "endDate": "2020"}, {"name": "Acme", "position": "Dev"}]}
    by = {f["key"]: f for f in bank.seed(profile)}
    assert bank.value_of(by["first_name"], profile) == "Dana" and bank.value_of(by["last_name"], profile) == "Levi Cohen"
    assert bank.value_of(by["linkedin"], profile).endswith("/in/d") and bank.value_of(by["current_company"], profile) == "Acme"
    assert by["email"]["confirmed"] and not by["work_authorization"]["confirmed"] and by["id_number"]["sensitive"]

def test_views_flag_missing_values(): ...   # id_number resolved "" -> missing True; resume (file) never missing

def test_clean_rejects_bad_fields():
    with pytest.raises(ValueError, match="key"): bank.clean([{**field, "key": "Bad Key"}])
    with pytest.raises(ValueError, match="resume"): bank.clean([f for f in seeded if f["key"] != "resume"])

def test_learn_alias_value_and_past_question(): ...
    # salary_expectation answered "20,000 ILS", label "Expected monthly salary" -> value set, confirmed, alias added
    # yes_no question "Do you need relocation help?" options ["כן","לא"] mapped to relocate, value "לא"
    #   -> questions == [{"text": "do you need relocation help", "options": ["כן", "לא"], "value": "לא"}]

def test_learn_new_field_and_job_only():
    # field "" + save "bank" -> new key "why_do_you_want_to_join_us", confirmed; save "job" -> fields unchanged

def test_routes_get_put(client):   # uses the tests.test_api client fixture (db)
    r = client.get("/api/field-bank"); assert r.status_code == 200 and any(f["key"] == "resume" for f in r.json["fields"])
    assert client.put("/api/field-bank", json={"fields": [{"key": "x y"}]}).status_code == 400
```

- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_bank.py -q`.
  Expected: FAIL (`ModuleNotFoundError: backend.apply.bank`).
- [ ] **Step 3: Implement** `backend/apply/bank.py` and the two routes.
- [ ] **Step 4: Run the tests.** Expected: PASS (whole suite still green).
- [ ] **Step 5: Commit:** `"Auto-apply: field bank seeded from the profile"`.

---

### Task 4: Resolving answers without AI

**Files:**
- Create: `backend/apply/answers.py`, `tests/test_apply_answers.py`

**Interfaces:**
- Consumes: `bank.value_of`, Field/Question/Answer shapes.
- Produces:
  - `normalize(text: str) -> str`: casefold; drop `(required)`, `(optional)`, `(אופציונלי)`, `*`; drop Hebrew points
    `U+0591–U+05C7`; every run of non-letter/non-digit characters (including `"`, `׳`, `״`, `.`) → one space; strip.
  - `STANDARD_NAMES: dict[str, str]` (control name → field key): `first_name, last_name, preferred_name, email, phone,
    resume` → same key; `cover_letter_text → cover_letter`; `location → city`; `_systemfield_name → full_name`;
    `_systemfield_email → email`; `_systemfield_phone → phone`; `_systemfield_resume → resume`;
    `_systemfield_location → city`; `name → full_name`; `org → current_company`; `urls[LinkedIn] → linkedin`;
    `urls[GitHub] → github`; `urls[Portfolio] → website`; `urls[Other] → website`.
  - `GUESS_THRESHOLD = 0.6` (token-set Jaccard, at least 2 shared tokens).
  - `match_option(value: str, options: list[str]) -> str | None`: equal after `normalize`; yes/no families
    `{"yes","y","true","כן"}` / `{"no","n","false","לא"}`; "decline" family — any of `decline`, `prefer not`,
    `don't wish`/`dont wish`/`do not wish`, `don't want`/`do not want`, `not to answer`, `not to disclose` — matches an
    option containing any of them; else `None`.
  - `resolve(questions: list[dict], fields: list[dict], profile: dict) -> list[dict]` — one Answer per question, in
    order. Matching order: past question (exact `normalize`d text + options) → `STANDARD_NAMES[q["name"]]` → exact
    label/alias → token overlap (`source="guessed"`, `known=False`). File questions: `resume` → `{"value":
    "{{resume}}", "source": "file", "known": True}`; other file questions → `missing` if required else `blank`.
    Matched field with empty value → `missing` (required) / `blank` (optional), `field` kept. Choice/yes_no/checkbox:
    value through `match_option`; no match → `missing` with `field` kept (Task 5 may pick). `known` is True only for a
    *confirmed* field matched by past question, standard name or exact label/alias, with a value that is exact or via
    `match_option`. `source` is `profile` for profile-linked fields, else `bank`. Unmatched → `missing`/`blank`,
    `field=""`.
  - `unknown(answers: list[dict]) -> list[dict]`: answers with `known` False, excluding `blank`.

- [ ] **Step 1: Write the failing tests** (one `fields = bank.seed(PROFILE)` with every field `confirmed=True` unless the
  test says otherwise):

```python
def test_standard_names_and_files():
    a = resolve([q("first_name", "First Name", name="first_name"), q("resume", "Resume/CV", kind="file", name="resume")], fields, PROFILE)
    assert (a[0]["value"], a[0]["source"], a[0]["known"]) == ("Dana", "profile", True)
    assert (a[1]["value"], a[1]["source"]) == ("{{resume}}", "file")

def test_labels_and_aliases_english_and_hebrew():
    a = resolve([q("q1", "Mobile Phone *"), q("q2", "* שם פרטי"), q("q3", "דוא״ל")], fields, PROFILE)
    assert [x["field"] for x in a] == ["phone", "first_name", "email"] and all(x["known"] for x in a)

def test_token_overlap_is_a_guess():
    [a] = resolve([q("q1", "LinkedIn Profile URL")], fields, PROFILE)
    assert (a["field"], a["source"], a["known"]) == ("linkedin", "guessed", False)

def test_unconfirmed_default_is_new():
    unconfirmed = [{**f, "confirmed": f["key"] != "work_authorization"} for f in fields]
    [a] = resolve([q("q1", "Are you legally authorized to work in Israel?", kind="yes_no", options=["Yes", "No"])], unconfirmed, PROFILE)
    assert (a["value"], a["known"]) == ("Yes", False)

def test_match_option_families():
    assert match_option("No", ["כן", "לא"]) == "לא"
    assert match_option("Decline to self-identify", ["Male", "Female", "I don't wish to answer"]) == "I don't wish to answer"
    assert match_option("Maybe", ["Yes", "No"]) is None

def test_past_question_is_known(): ...       # questions=[{"text": normalize(label), "options": [...], "value": "2-4 years"}]
def test_missing_blank_and_empty_values(): ...  # required unknown -> missing, field ""; optional unknown -> blank, value "";
                                                # salary_expectation empty + required -> missing, field "salary_expectation"
```

- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_answers.py -q`.
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `backend/apply/answers.py`.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: resolve form questions from the field bank"`.

---

### Task 5: AI mapping, option picking and drafting

**Files:**
- Create: `backend/apply/ai.py`, `tests/test_apply_ai.py`

**Interfaces:**
- Consumes: `answers.match_option`, `bank.value_of`, `tools.llm.call_json`, `verified_facts_sheet`, `strip_contacts`.
- Produces: `complete(client, questions: list[dict], answers: list[dict], fields: list[dict], profile: dict,
  job: dict) -> tuple[list[dict], str]` — returns updated answers and a message (`""` when fine). `client is None` →
  answers unchanged, message `"The AI provider is not set up, so new questions were left for you."`. Any exception
  from a call → answers as they were before that call, message `f"The AI could not help with new questions: {e}"`.

Calls (each through `call_json`, `max_tokens=4000`, strict JSON schemas):
1. **Map** — every answer with `source == "missing"` and `field == ""`: user text lists `{qid, label, kind, options}`
   and the bank's `{key, label, kind}` (never values). Reply `{"matches": [{"qid", "field"}]}`; `field` must be a bank
   key or `"none"`. A mapped answer takes the field's value (`match_option` for choices) → `source="ai_mapped"`.
2. **Pick** — choice/yes_no answers with a `field` whose value is non-empty, not sensitive, and failed
   `match_option`: send `{qid, label, value, options}`; reply `{"picks": [{"qid", "option"}]}`; an option not in the
   list is ignored → `source="ai_option"`.
3. **Draft** — still-`missing` required answers with `field == ""` (plus `cover_letter` long_text when required):
   system prompt: answer truthfully in the first person from VERIFIED FACTS only; short text one sentence; long text
   at most 120 words; for choices return one option exactly; return `""` when the facts don't support an answer. User
   text: the questions, `strip_contacts(profile, verified_facts_sheet(profile))`, `job["title"]`, `job["company"]`,
   and — only when one of them is `long_text` — `strip_contacts(profile, job["posting"])`. Reply `{"answers": [{"qid",
   "value"}]}`; empty values stay missing → `source="ai_drafted"`.
All AI-filled answers have `known=False`.

- [ ] **Step 1: Write the failing tests** (FakeClient from `tests/fake_llm.py`):

```python
def test_map_then_take_bank_value():
    client = FakeClient([{"matches": [{"qid": "q1", "field": "phone"}]}])
    out, msg = ai.complete(client, [q("q1", "How can we reach you by telephone?")], missing("q1"), fields, PROFILE, JOB)
    assert (out[0]["field"], out[0]["source"], out[0]["known"], msg) == ("phone", "ai_mapped", False, "")

def test_private_values_never_reach_the_ai():
    # questions needing all three calls; bank salary_expectation "23456" (sensitive); PROFILE name/email/phone set
    sent = json.dumps([c["messages"] for c in client.calls] + [c["system"] for c in client.calls], ensure_ascii=False)
    for secret in ("Dana Levi", "d@x.io", "050-1234567", "0501234567", "23456"):
        assert secret not in sent

def test_pick_must_be_an_offered_option(): ...      # reply "Maybe" for options ["Yes","No"] -> stays missing
def test_posting_only_sent_for_long_text(): ...     # JOB["posting"] marker absent for a short question, present for long_text
def test_failure_keeps_answers_and_reports():
    out, msg = ai.complete(FakeClient([RuntimeError("quota")]), qs, before, fields, PROFILE, JOB)
    assert out == before and "quota" in msg
def test_no_client(): ...                            # message starts "The AI provider is not set up"
```

- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_ai.py -q`.
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `backend/apply/ai.py`.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: AI suggestions for new form questions, without private values"`.

---

### Task 6: Where the form is, and the file to upload

**Files:**
- Create: `backend/apply/locate.py`, `backend/apply/files.py`, `tests/test_apply_locate.py`
- Modify: move `download_stem` from `backend/api/versions.py` to `backend/resumes.py` (versions.py imports it)

**Interfaces:**
- Produces:
  - `ATS_HOSTS = {"job-boards.greenhouse.io", "job-boards.eu.greenhouse.io", "boards.greenhouse.io", "jobs.lever.co",
    "jobs.eu.lever.co", "jobs.ashbyhq.com", "www.comeet.com", "comeet.com"}`
  - `resolve_apply_url(job: dict, feed: list[dict], fetch: Callable[[str], str] = backend.postings.fetch_html) -> str`
    — order: `job["apply_url"]`; a feed posting whose `data.url`, `data.apply_url` or `data.also_at[].url` equals a
    job link (compare `normalize_url(...)[0]`) → its `apply_url`, else built from its id (`greenhouse:{board}:{id}` →
    `https://job-boards.greenhouse.io/{board}/jobs/{id}`; `lever:…` → `https://jobs.lever.co/{board}/{id}/apply`;
    `ashby:…` → `https://jobs.ashbyhq.com/{board}/{id}/application`); a link on an `ATS_HOSTS` host → that link (Lever
    gains `/apply`, Ashby `/application` when missing); the first link's page (fetch errors ignored): Greenhouse embed
    `boards.greenhouse.io/embed/job_board/js?for=<token>` or `job-boards.greenhouse.io/embed/job_app?for=<token>` with
    `gh_jid=<id>` in the link or page → board URL; a `comeet.com/jobs/<company>/<uid>/<slug>/<pos>` URL in an iframe
    `src` or link → that URL; else the first link; no links → `""`.
  - `resume_file(version: dict, job: dict, accept: str, folder: Path) -> Path` — `.docx` when `accept` names only
    Word types (`.doc`, `.docx`, `application/msword`, `…wordprocessingml…`) or `to_pdf` raises `PdfUnavailable`;
    else `.pdf`; name `download_stem(version["resume"], job["title"], job["company"]) + ext`.

- [ ] **Step 1: Write the failing tests:** `test_apply_url_on_the_job_wins`, `test_feed_lookup_by_also_at`,
  `test_url_built_from_greenhouse_posting_id`, `test_ats_link_passthrough_adds_lever_apply`,
  `test_greenhouse_embed_with_gh_jid` (fetch returns a page with the embed script; link
  `https://www.acme.com/careers?gh_jid=123` → `https://job-boards.greenhouse.io/acme/jobs/123`),
  `test_comeet_iframe`, `test_fallback_and_empty`, `test_resume_file_formats` (monkeypatch `files.to_pdf` →
  `b"%PDF"`; `accept=".doc,.docx"` → `.docx`; `to_pdf` raising `PdfUnavailable` → `.docx`; default → `.pdf`; name
  starts with the profile name).
- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_locate.py -q`.
  Expected: FAIL.
- [ ] **Step 3: Implement** both modules and the `download_stem` move.
- [ ] **Step 4: Run the whole suite.** Expected: PASS (versions download tests unchanged).
- [ ] **Step 5: Commit:** `"Auto-apply: find the application form and render the upload"`.

---

### Task 7: Browser layer — reader, fillers, challenges

**Files:**
- Create: `backend/apply/browser.py`, `tests/test_apply_browser.py`, `tests/fixtures/apply/generic_form.html`

**Interfaces:**
- Produces:
  - `profile_dir() -> Path` (env `APPLY_BROWSER_DIR`, else `~/.local/share/resume-builder/browser`; created 0700)
  - `has_display() -> bool` (`DISPLAY` or `WAYLAND_DISPLAY` set)
  - `class BrowserBusy(Exception)`; `class FillError(Exception)`
  - `class Browser`: `page(self, *, headed: bool) -> Page` (lazy `sync_playwright().start()` +
    `chromium.launch_persistent_context(profile_dir(), headless=not headed, accept_downloads=False)`; relaunch when
    `headed` changes; a launch error mentioning `ProcessSingleton` or "already in use" → `BrowserBusy`);
    `close(self) -> None`.
  - `FORM_READER_JS: str` — returns Questions for the visible controls of a document: inputs (not hidden, submit,
    button, image, reset), selects, textareas, `[role=combobox]`, radio groups (one question per `name`, options =
    radio labels, label = `fieldset > legend` or group `aria-labelledby`), single checkboxes (`kind="checkbox"`).
    Label from `label[for]`, wrapping `label`, `aria-labelledby`, `aria-label`, `placeholder`, else the nearest
    preceding text. `required` from `required`/`aria-required` or a `*` in the label. `kind` from type/tag
    (`textarea → long_text`, `select → choice`, `select[multiple] → multi_choice`, `file → file` with `accept`,
    `number`, `date`, `tel/email/url/text → text`). Tags each control `data-rb-q`.
  - `read_form(frame) -> list[dict]`; `best_frame(page) -> Frame` (the frame with the most questions, main first on ties)
  - `fill_answer(frame, question: dict, answer: dict, files: dict[str, Path]) -> None` — skip `blank`/empty; text kinds
    `press_sequentially` (≤ 200 chars, delay `random.uniform(20, 60)`) else `fill`; `<select>` →
    `select_option(label=…)`; combobox → click, type, click the `[role=option]` whose text `normalize`s equal, else
    `FillError(f"No option “{value}” for “{label}”")`; radio → check the matching label; checkbox → check when the
    value is a yes; file → `set_input_files(files[placeholder])`; pause `150–400 ms` after each field.
  - `detect_challenge(page) -> str` — `"captcha"` (a visible reCAPTCHA challenge iframe `bframe`, an hCaptcha challenge
    iframe, or a Cloudflare Turnstile widget), `"code"` (a visible input whose label/placeholder matches
    `security code|verification code|one-time code|קוד אימות`), `"login"` (a visible `input[type=password]`), else `""`.
  - `page_text(page) -> str` (visible text of all frames); `form_errors(frame) -> list[str]` (visible `[role=alert]`,
    `[aria-invalid=true]` labels, `.error`/`.field-error` texts).

- [ ] **Step 1: Write the fixture and failing tests.** `generic_form.html`: labelled text inputs (one by `for`, one
  wrapped, one `aria-label`, one placeholder-only), a required star, a `<select>`, a radio `fieldset`, a consent
  checkbox, a file input `accept=".pdf,.doc,.docx"`, a textarea, an RTL Hebrew section (`שם פרטי *`), a custom
  combobox (`role=combobox` + `role=listbox` options shown on click), and an iframe (`srcdoc`) with a two-field form.
  Tests (module `pytestmark = pytest.mark.browser`; skip if `playwright` import or Chromium launch fails; plain
  `chromium.launch(headless=True)`, not the persistent profile):
  - `test_reader_finds_labels_kinds_required_and_options` — exact list of `(label, kind, required, options)`.
  - `test_best_frame_prefers_the_frame_with_the_form` — on a page whose main document has one input.
  - `test_fill_every_kind` — after filling, `frame.evaluate` reads back each value, the checked radio and checkbox, and
    the uploaded file name.
  - `test_missing_combobox_option_raises_fill_error`.
  - `test_detect_challenge_code_and_login` — `set_content` variants.
- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_browser.py -q -m
  browser`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `backend/apply/browser.py`.**
- [ ] **Step 4: Run the browser tests.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: browser layer (form reader, fillers, challenge detection)"`.

---

### Task 8: Recipes registry and the generic recipe

**Files:**
- Create: `backend/apply/sites/__init__.py`, `backend/apply/sites/generic.py`, `tests/test_apply_sites.py`,
  `tests/fixtures/apply/generic_apply.html`
- Modify: `tests/test_apply_browser.py`

**Interfaces:**
- Produces (`sites/__init__.py`):

```python
class Recipe:
    key = ""; name = ""
    def matches(self, url: str) -> bool: ...
    def form_url(self, url: str) -> str: ...                 # default: url
    def open(self, page, url: str): ...                      # -> Frame holding the form
    def questions(self, frame, url: str) -> list[dict]: ...  # default: browser.read_form(frame)
    def fill(self, frame, questions, answers, files) -> None: ...  # default: fill_answer per answer
    def submit(self, frame) -> None: ...
    def outcome(self, page) -> str: ...                      # "confirmed" | "error" | ""
    def enter_code(self, page, code: str) -> None: ...       # default: fill the code input, click submit
```
  - `BUILTIN: list[Recipe]` (filled by Tasks 12–15, in order Greenhouse, Comeet, Ashby, Lever); `GENERIC`.
  - `pick_recipe(url: str, recorded: list[dict], forced: str = "") -> Recipe` — `forced` key wins; then a recorded
    macro whose `pattern` matches (`fnmatch` on the URL without its scheme); then the first matching built-in; else
    `GENERIC`.
  - `is_trusted(key: str, recipes_doc: dict) -> bool` — `False` for `"generic"`; else `trusted.get(key, 0) >= 1`.
  - `trust(key: str) -> None` — increments `recipes.trusted[key]` in the `recipes` document.
- `generic.py` (`key="generic"`, `name="Any other page"`): `open` → `goto(url, wait_until="domcontentloaded")`, wait
  for network idle (max 10 s); when `best_frame` has fewer than 2 questions, click the first visible button or link
  whose text matches `APPLY_TEXTS`, wait again; return `best_frame(page)`. `submit` → the visible button matching
  `SUBMIT_TEXTS` inside the form's frame (prefer `type=submit`). `outcome` → `"confirmed"` when `page_text` matches
  `CONFIRM_TEXTS`; `"error"` when `form_errors` is non-empty; else `""`.

```python
APPLY_TEXTS = r"^\s*(apply( now| for this (job|position|role))?|הגש(ת)? מועמדות|הגישו מועמדות|שלח(ו)? (קורות חיים|קו\"ח)|להגשת מועמדות)\s*$"
SUBMIT_TEXTS = r"^\s*(submit( application| your application)?|send( application)?|apply|שלח|שליחה|הגש|הגשת מועמדות)\s*$"
CONFIRM_TEXTS = (r"thank(s| you) for (applying|your application|your interest)|application (was )?(submitted|received)"
                 r"|we('ve| have) received your application|your application has been (submitted|received|sent)"
                 r"|תודה על (הגשת )?(ה)?מועמדות|מועמדותך התקבלה|קורות החיים נשלחו|נשלח בהצלחה|קיבלנו את (פנייתך|מועמדותך)")
```

- [ ] **Step 1: Write the failing tests.** `tests/test_apply_sites.py` (no browser): `test_pick_order` (forced >
  recorded > built-in > generic, using a stub built-in), `test_recorded_pattern_without_scheme`,
  `test_trust` (db: `trust("greenhouse")` → `is_trusted("greenhouse", doc)`; generic never). Browser test
  `test_generic_apply_flow` on `generic_apply.html` (an "Apply now" button reveals the form; submit shows "Thank you
  for applying!"; a second variant shows a `role=alert` error): `open` finds the form, `submit` + `outcome` →
  `"confirmed"`, error variant → `"error"`.
- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_sites.py
  tests/test_apply_browser.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the registry and generic recipe.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: recipe registry and the generic recipe"`.

---

### Task 9: The runner — one application through its states

**Files:**
- Create: `backend/apply/runner.py`, `tests/test_apply_runner.py`, `tests/fake_browser.py`

**Interfaces:**
- Consumes: store (Task 1), `bank.load`, `answers.resolve`, `ai.complete`, `locate.resolve_apply_url`,
  `files.resume_file`, `sites.pick_recipe`/`is_trusted`/`trust`.
- Produces:

```python
class Session(Protocol):
    recipe_key: str
    def questions(self) -> list[dict]: ...
    def fill(self, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None: ...
    def screenshot(self) -> bytes: ...
    def submit(self) -> str: ...        # "confirmed" | "error" | "" (no confirmation seen)
    def challenge(self) -> str: ...     # WAITING value
    def enter_code(self, code: str) -> None: ...
    def close(self) -> None: ...

class Driver(Protocol):
    def open(self, recipe_key: str, url: str, *, headed: bool) -> Session: ...

@dataclass
class Context:
    driver: Driver
    client: Callable[[], object | None]                   # the AI client, or None when not set up
    wait: Callable[[int, str, float], str | None]         # (app_id, what, seconds) -> "code:<digits>" | "cancel" | None
    folder: Path                                          # scratch folder for the rendered file

def run(app: dict, ctx: Context) -> None                  # app as claimed: status "preparing" or "submitting"
```

Policy (the part the tests pin):
1. Job or version gone → `failed`, error `"The job or its saved resume was deleted."`.
2. URL: `app["apply_url"] or resolve_apply_url(...)`; `""` → `failed`, `"No link to apply at: add the application
   form link on the job."`. Recipe: `pick_recipe(url, recorded, forced=app["recipe"])`; store `recipe`, `apply_url`.
3. Open with `headed = (app["attended"] or settings()["show_browser"]) and browser.has_display()`; check
   `challenge()` → step 7.
4. **preparing:** questions → `resolve` → `ai.complete` (client from `ctx.client()`; its message goes into `needs`).
   Answers approved earlier (same `qid`, `known=True` in `app["answers"]`) replace fresh ones. Stop when `mode ==
   "review"`, `dry_run`, `unknown(answers)` is non-empty, or the recipe isn't trusted. Stopping: render the file, `fill`,
   screenshot event `"filled"`, status `filled` (dry run) or `review`; `needs` lists counts — `"2 new answers to
   check"`, `"1 required question has no answer"`, `"This site has no approved submission yet"`, plus the AI message.
   Not stopping → step 6.
5. **submitting (after approval):** re-read questions; any question with no approved answer whose answer would be
   `missing` or new, or any required question absent from the approved set → back to `review` (fill + screenshot) with
   `needs = "The form changed since you approved it: N new questions."`; else step 6 with the approved answers.
6. **Submit:** render file, `fill`, status `submitting`, `submit()`:
   `"confirmed"` → `submitted`, `submitted_at`, screenshot event, `store.update_job(job_id, sent_version_id=version_id,
   sent_at=now)`, `trust(recipe.key)`; `"error"` → `review`, `needs = "The form shows an error after Submit: see the screenshot and the
   log."` (nothing was sent), screenshot; `""` → `challenge()` set → step 7, else `unsure`,
   `needs = "No confirmation came after Submit. Check whether it was sent."`, screenshot.
7. **Challenge:** not attended → `needs_you`, `waiting_for = kind`, `needs` one of `"A captcha appeared: press I'm
   here and solve it in the browser window."`, `"The site sent a verification code to your email: press I'm here and
   type it in."`, `"The site asks you to sign in: use Sign in to a site, then I'm here."`; screenshot; close.
   Attended → `waiting_for = kind`; code: `ctx.wait(app_id, "code", 600)` → `enter_code`, then the outcome as in 6;
   captcha/login: poll `challenge()` every 2 s up to 600 s, then continue where it was; timeout → `failed`,
   `"Nobody answered in 10 minutes."`. `ctx.wait` returning `"cancel"` at any point → `cancelled`.
8. Any exception → `failed` with the error text and a screenshot when the session is open; the session is always
   closed; `waiting_for` reset to `""` on leaving a wait; `attended` reset to False when the run ends.

`tests/fake_browser.py`: `FakeDriver(sessions: list[FakeSession])`, `FakeSession(questions, submit_result="confirmed",
challenges=[...])` recording `filled_with`, `submitted`, `closed`, `codes`.

- [ ] **Step 1: Write the failing tests** (db fixture; a seeded job with profile, version, apply_url
  `https://job-boards.greenhouse.io/acme/jobs/1`; bank with `confirmed=True` everywhere; `trust("greenhouse")` unless
  the test says otherwise):
  - `test_auto_known_answers_submit_and_mark_job_sent` — status `submitted`; job `sent_version_id == version_id`;
    events include `"submitted"` with a shot; session closed.
  - `test_auto_new_answer_stops_for_review` — an unconfirmed default → `review`, `needs` contains `"1 new answer to
    check"`, session filled, not submitted.
  - `test_review_mode_always_stops`; `test_untrusted_site_stops_in_auto`; `test_dry_run_ends_filled_never_submits`.
  - `test_approved_answers_are_used_when_submitting` (status `submitting`, stored answers `known=True`).
  - `test_form_changed_after_approval_goes_back_to_review` (Review Focus 1).
  - `test_no_confirmation_is_unsure_and_job_not_marked`; `test_form_error_goes_back_to_review`.
  - `test_unattended_challenge_needs_you_and_closes`; `test_attended_code_is_entered_then_confirmed` (`ctx.wait`
    returns `"code:123456"`; session `codes == ["123456"]`; status `submitted`).
  - `test_cancel_while_waiting`.
  - `test_deleted_version_fails_cleanly` (Review Focus 4).
  - `test_ai_not_set_up_stops_with_message` (Review Focus 3): `ctx.client` returns None; an unknown required
    question → `review`, `needs` contains `"AI provider is not set up"`.
- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_runner.py -q`.
  Expected: FAIL (`ModuleNotFoundError: backend.apply.runner`).
- [ ] **Step 3: Implement `backend/apply/runner.py`** (status writes through `store.update_application` and
  `store.add_event` only).
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: run one application (review, submit, challenges, unsure)"`.

---

### Task 10: The worker thread and the Playwright driver

**Files:**
- Create: `backend/apply/driver.py`, `backend/apply/worker.py`, `tests/test_apply_worker.py`
- Modify: `backend/cli.py` (command `apply-dry-run`)

**Interfaces:**
- Produces:
  - `driver.PlaywrightDriver(browser: Browser)` implementing `Driver`; its session delegates to the recipe
    (`open`/`questions`/`fill`/`submit`/`outcome`/`enter_code`) and `browser.detect_challenge`, screenshots
    `page.screenshot(full_page=True)`. On a `""`/`"error"` outcome it records `form_errors` as an event message.
  - `worker.kick() -> None` — starts the thread unless running or `APPLY_WORKER == "0"`.
  - `worker.send(app_id: int, command: str, value: str = "") -> None` — `"cancel"` or `"code"`.
  - `worker.release_browser(timeout: float = 30) -> bool` / `worker.resume_browser() -> None` — for the recorder.
  - `worker.run_once(ctx: runner.Context) -> bool` — claim one and run it (False when nothing to do).
  - `worker.context() -> runner.Context` — the real one (PlaywrightDriver over a shared `Browser`; client from
    `tools.llm.make_client(store.get_doc("llm_provider", "gemini"))`, `None` on `LLMUnavailable`; `wait` reading the
    command queue; a fresh `tempfile.mkdtemp()` folder per application, removed afterwards).
  - Loop: `repair_stale(2 min)` at start; `run_once`; between applications sleep `random.uniform(3, 8)`; idle → sleep
    2 s, exit after 60 s idle; a side thread calls `store.heartbeat(current_id)` every 30 s; `BrowserBusy` → put the
    application back to `queued` with `needs = "Another copy of the app is using the browser."` and stop the loop.
  - CLI: `flask --app backend apply-dry-run JOB_ID` — creates a dry-run application (current resume, no shorts) and
    runs it in the foreground with the real context; prints questions, answers (source, known) and the screenshot path
    it saves under the system temp folder.

- [ ] **Step 1: Write the failing tests** (db + FakeDriver): `test_run_once_claims_and_runs`,
  `test_run_once_returns_false_when_idle`, `test_send_code_reaches_wait` (`send(id, "code", "42")`, then
  `context().wait(id, "code", 1)` → `"code:42"`), `test_kick_is_a_no_op_when_disabled`.
- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_worker.py -q`.
  Expected: FAIL.
- [ ] **Step 3: Implement** `driver.py`, `worker.py` and the CLI command.
- [ ] **Step 4: Run the tests.** Expected: PASS. Then a smoke run against the generic fixture served locally:
  `.venv/bin/python -m http.server -d tests/fixtures/apply 8765 &` and a job with `apply_url
  http://127.0.0.1:8765/generic_apply.html` → `flask --app backend apply-dry-run <id>` prints answers and ends
  `filled`.
- [ ] **Step 5: Commit:** `"Auto-apply: worker thread, Playwright driver and apply-dry-run"`.

---

### Task 11: API routes

**Files:**
- Modify: `backend/api/applications.py`, `tests/test_apply_api.py`

**Interfaces:**
- Consumes: store, `bank.learn/save/load`, `worker.kick/send`, `backend.api.versions._save` (saves a version, returns
  it), `backend.api.jobs.get_job/job_resume`.
- Produces (all JSON; 404 via `found`; errors via `ApiError`):
  - `POST /jobs/<id>/apply {short?: [str], mode?: "auto"|"review", dry_run?: bool}` → 201 application. `mode` defaults
    to `apply_settings.mode`. `ApplicationActive` → 409 `"This job already has an application in progress."` or
    (`sent`) `"This job's application was already sent."`, with `application_id`.
  - `GET /applications` → `{"applications": [...], "needs_you": n}` (`n` counts `review` + `needs_you` + `unsure`);
    kicks the worker when any is `queued`/`approved`.
  - `GET /applications/<id>` → application + `events`; `GET /applications/<id>/events/<eid>/shot` → `image/png`.
  - `POST /applications/<id>/approve {answers: [{qid, value, save}]}` — only from `review` (else 409 `"Only an
    application waiting for review can be approved."`); a required question with an empty value → 400 `"Answer every
    required question first."`; merges values, marks every answer `known=True`, applies `bank.learn` for `save ==
    "bank"` and saves the bank; status `approved`; kick.
  - `cancel` (any ACTIVE except `submitting` → `cancelled`, and `worker.send(id, "cancel")`; `submitting` → 409 `"It
    is being sent right now."`), `retry` (`failed`/`cancelled`/`needs_you` → `queued`), `here` (`needs_you`/`failed`
    → `queued`, `attended=True`), `input {code}` (only while `waiting_for == "code"`; digits/letters, 4–10 chars),
    `mark-sent` (`unsure` → `submitted` + job sent), `submit-again` (`unsure` → `approved`, `attended=True`). Each
    returns the application; wrong state → 409; a second active application on retry → 409. Every change to
    `queued` or `approved` calls `worker.kick()`. (The spec's separate `PUT …/answers` is folded into `approve`: edits
    stay in the browser until approval.)
  - `GET/PUT /apply/settings` — validates `mode` and `show_browser` (400 otherwise).

- [ ] **Step 1: Write the failing tests** (Flask client, worker disabled): `test_send_saves_version_and_queues`,
  `test_send_twice_conflicts` (Review Focus 5: second POST → 409 with `application_id`),
  `test_approve_learns_and_queues` (an app moved to `review` with a new answer `save="bank"` → bank has the alias,
  status `approved`), `test_approve_requires_review_and_answers`, `test_cancel_retry_here`,
  `test_mark_sent_marks_the_job`, `test_input_only_while_waiting_for_code`, `test_settings_validation`,
  `test_shot_is_png`.
- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_api.py -q`.
  Expected: FAIL (404s).
- [ ] **Step 3: Implement the routes.**
- [ ] **Step 4: Run the whole suite.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: API for sending, reviewing and tracking applications"`.

---

### Tasks 12–15: Built-in recipes

Each built-in recipe task has the same steps; the per-site facts follow. Fixtures are captured from a live posting in
your feed (`store.load_feed()` → a posting of that source) with a short script that loads the form page in headless
Chromium, waits for network idle and saves `page.content()` to `tests/fixtures/apply/<site>.html` (Greenhouse also
saves the questions API reply to `greenhouse_questions.json`). Live facts below are starting points: **verify each on
the live form and fix the recipe to what the page actually does.**

- [ ] **Step 1: Capture the fixture(s).**
- [ ] **Step 2: Write the failing tests** in `tests/test_apply_sites.py` (URL matching and `form_url`, no browser)
  and `tests/test_apply_browser.py` (the recipe's `questions()` on the fixture: expected ids/labels/kinds for the
  standard fields; the submit button found by `submit`'s locator, checked with `locator.count() == 1` instead of
  clicking).
- [ ] **Step 3: Run to make sure they fail.**
- [ ] **Step 4: Implement the recipe** and append it to `BUILTIN`.
- [ ] **Step 5: Run the tests.** Expected: PASS.
- [ ] **Step 6: Live dry runs** on 2–3 current postings of that site: Tailor resume in the app, then
  `flask --app backend apply-dry-run <job id>`; open each screenshot and check every field shows the right value and
  nothing was submitted. Fix and repeat until clean.
- [ ] **Step 7: Commit:** `"Auto-apply: <Site> recipe"`.

**Task 12: Greenhouse** (`sites/greenhouse.py`, key `greenhouse`). Matches the three Greenhouse hosts. `parse(url) ->
(board, job_id)` from `/<board>/jobs/<id>`. `questions`: `http_get(f"https://boards-api.greenhouse.io/v1/boards/{board}
/jobs/{id}?questions=true")` (reuse `backend.feed.boards.http_get`) → Questions: `questions[]` +
`location_questions[]` (skip `input_hidden`) + `compliance[]`/`demographic_questions` when present; per question take
its first field, except a required cover letter takes `cover_letter_text` (long_text); kinds `input_text → text`,
`textarea → long_text`, `input_file → file`, `multi_value_single_select → choice` (options = `values[].label`; exactly
`Yes`/`No` → `yes_no`), `multi_value_multi_select → multi_choice`; `id = name = field name`; `locator = f"#{name}"`
(verify: inputs use `id=<name>`; selects are comboboxes with that id). API failure → `read_form`. Submit: the button
named `Submit application`. Outcome: URL contains `/confirmation` or `CONFIRM_TEXTS`. Code challenge: Greenhouse shows
a "security code" step after submit with one input per character — `enter_code` types one character per input, then
clicks submit again.

**Task 13: Comeet** (`sites/comeet.py`, key `comeet`). Matches `comeet.com` / `www.comeet.com` paths starting
`/jobs/`. The hosted page carries the form on the page (sometimes in an iframe from `comeet.co`), so `open` → goto,
click an `Apply`/`Apply for this position`/`הגש מועמדות` button when the form isn't visible, return `best_frame`.
Expect First name, Last name, Email, Phone, LinkedIn, Resume upload, Cover letter, custom questions (often Hebrew).
Submit: `Submit`/`Submit application`/`שלח`. Outcome: `CONFIRM_TEXTS`.

**Task 14: Ashby** (`sites/ashby.py`, key `ashby`). Matches `jobs.ashbyhq.com`; `form_url` adds `/application`. Field
names `_systemfield_name`, `_systemfield_email`, `_systemfield_phone`, `_systemfield_resume`, `_systemfield_location`
(an autocomplete combobox: type the city, choose the first option that contains it). Yes/No questions are two
`<button>`s in a labelled container: `questions` adds them as `yes_no` (extra reader JS in the recipe) and `fill`
clicks the button whose text equals the answer. Submit: `Submit Application`. Outcome: `CONFIRM_TEXTS` (Ashby says
"Thanks for applying" / "successfully submitted").

**Task 15: Lever** (`sites/lever.py`, key `lever`). Matches `jobs.lever.co` and `jobs.eu.lever.co`; `form_url` adds
`/apply`. Field names `name`, `email`, `phone`, `org`, `urls[LinkedIn]`, `urls[GitHub]`, `urls[Portfolio]`,
`urls[Other]`, `resume` (file), `comments`; custom questions `cards[<uuid>][field<n>]`; EEO selects `eeo[gender]`,
`eeo[race]`, `eeo[veteran]`. Submit: `#btn-submit`. Outcome: URL ends `/thanks` or `CONFIRM_TEXTS`. Lever may show an
hCaptcha on submit → `detect_challenge` handles it.

---

### Task 16: Frontend — send, status, form link

**Files:**
- Create: `frontend/src/lib/apply.ts`, `frontend/src/lib/apply.test.ts`, `frontend/src/features/apply/SendButton.tsx`,
  `frontend/src/features/apply/ApplicationChip.tsx`
- Modify: `frontend/src/api/types.ts`, `frontend/src/api/hooks.ts`, `frontend/src/pages/JobPage.tsx` (header, next to
  `DownloadButtons`, passing `fit.used`), `frontend/src/pages/JobsPage.tsx` (chip column),
  `frontend/src/features/workspace/DetailsPanel.tsx` ("Application form link" via `InlineEdit` → `PATCH apply_url`)

**Interfaces:**
- Produces (`types.ts`): `ApplicationStatus`, `Question`, `Answer`, `ApplyEvent`, `Application`,
  `ApplicationSummary`, `BankField`, `ApplySettings`, `RecipeInfo`; `JobSummary.application: {id: number; status:
  ApplicationStatus} | null`.
- Produces (`hooks.ts`): `keys.applications`, `keys.application(id)`, `keys.fieldBank`, `keys.applySettings`,
  `keys.recipes`; `useApplications()` (refetch every 3 s while any status is active), `useApplication(id)` (every 2 s
  while active), `useFieldBank()`, `useApplySettings()`, `useRecipes()`.
- Produces (`lib/apply.ts`): `ACTIVE_STATUSES`; `STATUS_LABEL` (queued "Queued", preparing "Filling…", review "Needs
  you", approved "Approved", submitting "Sending…", submitted "Sent", unsure "Check if sent", needs_you "Needs you",
  filled "Dry run done", failed "Failed", cancelled "Cancelled"); `statusTone(s): 'ok' | 'warn' | 'bad' | 'muted'`;
  `bucket(s): 'needs' | 'progress' | 'sent' | 'other'`; `PROVENANCE_LABEL` (bank "Bank", profile "Profile", file
  "File", guessed "Guessed", ai_mapped "AI matched", ai_option "AI picked", ai_drafted "AI draft", missing "Missing",
  blank "Left blank"); `isNew(a: Answer): boolean`.
- `SendButton({ jobId, short, application })`: primary "Send application" + a dropdown with the two mode choices
  (default from `useApplySettings`) and "Dry run (fill, don't send)"; hidden behind the chip while an application is
  active or sent; on 409 shows the API message; on success invalidates jobs/job/applications and toasts "Sending:
  follow it on Applications".
- `ApplicationChip({ application })`: `StatusBadge`-style pill with `STATUS_LABEL`, linking to
  `/applications?open=<id>`.

- [ ] **Step 1: Write the failing tests** (`lib/apply.test.ts`): `bucket` for every status; `STATUS_LABEL` covers every
  status; `isNew` true for guessed/ai_* and unconfirmed (`known=false`) answers, false for blank; a render test of
  `ApplicationChip` showing "Needs you" with the right link.
- [ ] **Step 2: Run to make sure they fail.** Run: `npm --prefix frontend test -- --run`. Expected: FAIL (module not
  found).
- [ ] **Step 3: Implement** the types, hooks, lib, components and page changes.
- [ ] **Step 4: Run tests and build.** Run: `npm --prefix frontend test -- --run && npm --prefix frontend run build`.
  Expected: PASS, build succeeds.
- [ ] **Step 5: Commit:** `"Auto-apply: Send application on the job page, status chips, form link"`.

---

### Task 17: Frontend — Applications page: queue and review

**Files:**
- Create: `frontend/src/pages/ApplicationsPage.tsx`, `frontend/src/features/apply/QueueTab.tsx`,
  `frontend/src/features/apply/ReviewPanel.tsx`, `frontend/src/features/apply/AnswerRow.tsx`
- Modify: `frontend/src/main.tsx` (route `applications`), `frontend/src/app/AppShell.tsx` (nav item "Applications"
  under Jobs, icon `Send`, badge = `needs_you`), `frontend/src/lib/apply.ts` (+ tests)

**Interfaces:**
- Produces (`lib/apply.ts`): `approvalPayload(questions: Question[], answers: Answer[], edits: Record<string,
  {value: string | string[]; save?: 'bank' | 'job'}>) -> {answers: {qid, value, save}[]}` (new answers default to
  `save: 'bank'` except `long_text` → `'job'`); `canApprove(questions, answers, edits) -> boolean` (every required
  question has a non-empty value).
- `ApplicationsPage`: `PageHeader` "Applications"; tabs Queue / Field bank / Site macros (`?tab=`); `?open=<id>` opens
  the review panel.
- `QueueTab`: grouped sections Needs you, In progress, Sent, Other (`bucket`), each a `DataTable` (Job · company, site
  = recipe name, status chip, updated time).
- `ReviewPanel` (`DetailDrawer wide`): `needs` in an `Alert`; actions by status — review: "Approve & send" (disabled
  unless `canApprove`); needs_you: "I'm here: run it now"; failed/cancelled: "Retry"; unsure: "Mark as sent" and
  "Submit again" (each behind `ConfirmDialog`); active and not submitting: "Cancel"; `waiting_for === 'code'`: an
  input + "Send code". Body: `AnswerRow` per question (label, `*` when required, editor by kind — `Input`,
  `Textarea`, a `select` of options, Yes/No `Segmented` — provenance badge, and for new answers a `Segmented` "Save
  to bank | This job only"); link to the resume version; the newest screenshot (`<img>` of the shot route); the event
  log (time, message).

- [ ] **Step 1: Write the failing tests:** `approvalPayload` defaults and edits; `canApprove` false with an empty
  required value, true once edited.
- [ ] **Step 2: Run to make sure they fail.** Expected: FAIL.
- [ ] **Step 3: Implement** the page, components, route and nav badge.
- [ ] **Step 4: Run tests and build.** Expected: PASS. Then `make dev`, open `/applications`, and with a dry-run
  application from Task 10 check the panel shows answers, the screenshot and the log.
- [ ] **Step 5: Commit:** `"Auto-apply: Applications page with review and approval"`.

---

### Task 18: Frontend — field bank and settings

**Files:**
- Create: `frontend/src/features/apply/FieldBankTab.tsx`
- Modify: `frontend/src/pages/SettingsPage.tsx` (section "Applying"), `frontend/src/lib/apply.ts` (+ tests)

**Interfaces:**
- Produces (`lib/apply.ts`): `fieldKey(label: string, taken: string[]) -> string` (same rule as the backend's `slug` +
  `_2`, `_3`).
- `FieldBankTab`: `DataTable` of fields — label, value (`Input`; profile-linked fields show the resolved value
  read-only with a "From profile" badge linking to `/profile`), kind, aliases (chips, removable), sensitive (`Switch`),
  confirmed (a "Confirm" button for unconfirmed fields); filter "Missing only"; "Add a field" row (label, kind);
  delete for own fields except `resume` and `cover_letter`; one "Save changes" button (PUT the whole list, disabled
  when unchanged, API errors as toasts).
- Settings "Applying" section: `Segmented` with the two mode labels from Global Constraints and a `Switch` "Show the
  browser while applying"; saves via `PUT /apply/settings`.

- [ ] **Step 1: Write the failing test:** `fieldKey("Expected salary (ILS)", ["expected_salary_ils"])` →
  `"expected_salary_ils_2"`; Hebrew label keeps Hebrew letters.
- [ ] **Step 2: Run to make sure it fails.** Expected: FAIL.
- [ ] **Step 3: Implement** the tab and the settings section.
- [ ] **Step 4: Run tests and build.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: field bank tab and Applying settings"`.

---

### Task 19: Recorded macros and sign-in (backend)

**Files:**
- Create: `backend/apply/recorder.py`, `backend/apply/sites/recorded.py`, `tests/test_apply_recorder.py`,
  `tests/fixtures/apply/codegen_sample.py`
- Modify: `backend/api/applications.py` (recipe routes), `backend/apply/sites/__init__.py` (recorded recipes in
  `pick_recipe`)

**Interfaces:**
- Produces (`recorder.py`):
  - `parse_codegen(source: str) -> tuple[list[dict], list[str]]` — Steps and unsupported lines, via `ast` only (the
    source is never executed). Accepted: `page`/`pageN`/popup variables calling `goto`, `click`, `dblclick`, `fill`,
    `press`, `check`, `uncheck`, `select_option`, `set_input_files` on chains of `get_by_role(name=, exact=)`,
    `get_by_label`, `get_by_text`, `get_by_placeholder`, `get_by_test_id`, `locator`, `frame_locator`,
    `.content_frame`, `nth`, `first`, `filter`; `with page.expect_popup() as x:` → a `popup` step and later steps on
    `x.value`; `expect(...)` assertions → `wait` steps. Boilerplate (`run`, `sync_playwright`, `browser`/`context`
    setup and close) is ignored; anything else is returned as unsupported.
  - `bind_values(steps: list[dict], fields: list[dict], profile: dict) -> tuple[list[dict], list[dict], list[str]]` —
    `fill` values equal (after `strip`) to a field's value become `{{key}}`; `upload` → `{{resume}}`; a fill whose
    target text contains `password` or `סיסמה` is dropped with the warning `"A password step was left out: use Sign
    in to a site instead."`; returns (steps, literals `[{"step": i, "value": v}]`, warnings).
  - `start_recording(url: str) -> str` — needs `has_display()` (else `RecorderUnavailable("Recording needs the
    desktop: start the app from your desktop session.")`); `worker.release_browser()`; runs `[sys.executable, "-m",
    "playwright", "codegen", "--target", "python", "--user-data-dir", profile_dir(), "-o", out, url]` with `out` in a
    fresh 0700 temp folder; a thread waits for exit, parses, binds, deletes the folder, stores `{"status": "done",
    "steps", "literals", "warnings", "unsupported"}` (or `"error"`) in a module dict by id; `worker.resume_browser()`.
  - `recording(rec_id: str) -> dict | None`
  - `start_sign_in(url: str) -> None` — same release/resume around `playwright open --user-data-dir <profile> <url>`.
  - `run_steps(page, steps: list[dict], values: dict[str, str], files: dict[str, Path], *, start: int = 0,
    stop: int | None = None) -> Page` — locates by `target` inside `frames`, substitutes `{{key}}`, follows popups.
- Produces (`sites/recorded.py`): `Recorded(entry: dict)` — `questions` = one Question per distinct `{{key}}` (label
  and kind from the bank, `required=True`, `id=key`); `fill` = `run_steps(..., stop=submit_step)`; `submit` = run
  from `submit_step` to the end; `outcome` = generic.
- Routes: `GET /recipes` → `{"builtin": [{key, name, trusted}], "recorded": [entry + trusted]}`; `POST /recipes/sign-in
  {url}`; `POST /recipes/record {url}` → `{"id"}`; `GET /recipes/record/<id>`; `POST /recipes {name, pattern, steps,
  submit_step}` (re-validates step shapes; key `recorded:<slug(name)>`); `DELETE /recipes/<key>` (recorded only);
  `POST /recipes/<key>/test {job_id}` → a dry-run application with `recipe=key`. `RecorderUnavailable` → 409.

- [ ] **Step 1: Write the fixture and failing tests.** `codegen_sample.py`: realistic codegen output — `goto`, a
  `get_by_role("button", name="שלח קורות חיים")` click, fills of the profile email and phone, a password fill,
  `set_input_files("CV.pdf")`, `locator("#apply-frame").content_frame.get_by_label("City").fill("Haifa")`, an
  `expect_popup` block, an `expect(...).to_be_visible()`, a `page.evaluate("…")`, and `import os; os.system("touch
  /tmp/rb-pwned")`. Tests: `test_parse_steps_and_frames_and_popup`, `test_unsupported_lines_are_reported` (includes
  `evaluate` and `os.system`), `test_parse_never_executes` (`/tmp/rb-pwned` doesn't exist afterwards),
  `test_bind_values_placeholders_and_password_warning` (`{{email}}`, `{{phone}}`, `{{resume}}`, `{{city}}`; the
  password step gone; a literal kept and listed), `test_recipe_routes` (save, list with `trusted: false`, delete; test
  creates a dry-run application with that recipe), browser test `test_run_steps_on_fixture` (steps against
  `generic_apply.html`).
- [ ] **Step 2: Run to make sure they fail.** Run: `.venv/bin/python -m pytest tests/test_apply_recorder.py -q`.
  Expected: FAIL.
- [ ] **Step 3: Implement** the recorder, the recorded recipe and the routes.
- [ ] **Step 4: Run the whole suite.** Expected: PASS.
- [ ] **Step 5: Commit:** `"Auto-apply: record macros with Playwright's recorder; sign in to sites"`.

---

### Task 20: Frontend — site macros

**Files:**
- Create: `frontend/src/features/apply/MacrosTab.tsx`, `frontend/src/features/apply/RecordDialog.tsx`
- Modify: `frontend/src/pages/ApplicationsPage.tsx`

**Interfaces:**
- `MacrosTab`: a list of built-in recipes (name, "Trusted" / "Not trusted yet") and recorded macros (name, pattern,
  trusted, "Test" → pick a job → dry run → opens its review panel, "Delete" behind `ConfirmDialog`); buttons "Sign in
  to a site" (URL prompt → `POST /recipes/sign-in`) and "Record a macro".
- `RecordDialog`: URL input → `POST /recipes/record` → polls `GET /recipes/record/<id>` every 2 s ("Recording… close
  the recorder window when you're done") → the review: the steps (action, target, value with placeholders shown as
  chips), literal values each with "Keep as typed" or a bank field select, warnings and unsupported lines, a
  submit-step select (default the last click), a name and a URL pattern (default `<host>/*`) → "Save macro"
  (`POST /recipes`).

- [ ] **Step 1: Write the failing test** for a pure helper in `lib/apply.ts`: `defaultPattern(url)` →
  `"www.alljobs.co.il/*"`; `lastClick(steps)` → the index of the last `click` step.
- [ ] **Step 2: Run to make sure it fails.** Expected: FAIL.
- [ ] **Step 3: Implement** the tab and dialog.
- [ ] **Step 4: Run tests and build.** Expected: PASS. Then in `make dev`: Record on a local fixture page, save, Test.
- [ ] **Step 5: Commit:** `"Auto-apply: site macros tab with recording and review"`.

---

### Task 21: Docs and the end-to-end check with you

**Files:**
- Modify: `README.md` (Setup: `.venv/bin/playwright install chromium`; Running: the worker needs the desktop session;
  a new "**Applications**" bullet under *The app*; `apply-dry-run` under the command-line section; the Layout table
  row for `backend/apply/`), `components/README.md` only if it lists documents.

- [ ] **Step 1: Write the README changes.**
- [ ] **Step 2: Full verification.** Run: `make test`. Expected: all backend tests (browser ones included, Chromium
  installed) and frontend tests pass, build succeeds.
- [ ] **Step 3: Ask the user to fill the gaps** (one message): the empty bank values (ID number, salary expectation,
  notice period, levels…) and confirming the seeded defaults; signing in to AllJobs, Drushim and GotFriends with "Sign
  in to a site" and recording their "send CV" macros; a quick look at a Comeet form in Hebrew if the aliases missed
  labels.
- [ ] **Step 4: End to end with the user:** they pick a real job they want, press Send application in Review mode,
  approve in the app, and the application ends `submitted` with a confirmation screenshot and the job marked sent.
- [ ] **Step 5: Commit:** `"Auto-apply: docs"`, then superpowers:finishing-a-development-branch.
