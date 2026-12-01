# Resume Builder: Streamlit → React + Flask + Postgres job tracker

## Context

The GUI in `tools/gui.py` (~1,130 lines of Streamlit, plus `tools/gui_kit.py`) has run into Streamlit's limits:
- Keeping state across pages takes workarounds.
- Switching to dark mode reloads the page.
- Edits last only for the session.
- Tables are capped at 1,000 rows.
- Generate and Match overlap.

Data is spread over ~10 files in `components/` and `profile/`.

**Goal (decided with you):**
- A **React website on a Flask API, with Postgres as the single source of truth**.
- **Single user, localhost only, English interface.** Hebrew content still displays right-to-left.
- Redesigned as a **job tracker** that links **job links ↔ posting text ↔ resumes**:
  - You add a job by link, following the flow in your reference screenshots.
  - The app reads the posting from the page, or from text or a screenshot you paste.
  - You fill in only the fields it isn't sure about.
  - The job becomes the workspace where you tailor its resume.
  - Each job keeps its links, posting, notes, contacts, saved resume versions, and the version you sent.
- **Navigation:** Jobs, Resumes, Library (Parts, Keywords), Profile, Settings.
- **Out of scope (by your answers):**
  - Stage pipeline, dates and source fields.
  - Reading postings with an LLM; screenshots are read with local OCR.
  - Importing the ~250 past CVs.

The logic modules (`generate`, `matching`, `keywords`, `parts`, `extract`, `status`, `llm`) are reused unchanged.
Parity rule: the same posting, options and data produce the same resume as today.

## Step 0: the CLAUDE.md directive (as you asked)

There is no project CLAUDE.md yet, so I'll append a section to your global `~/.claude/CLAUDE.md`, outside the
CodeGraph markers. Say so if you want it in a new project `CLAUDE.md` instead.

```markdown
## Code design

- Build components (UI components, modules, functions) to be as modular and reusable as possible: one clear job
  each, shared building blocks instead of near-copies, and no page-specific logic inside generic components.
- Keep solutions as simple as possible: the fewest moving parts, dependencies and abstractions that meet the need.
  No speculative features, options or layers.
```

The rest of this plan follows it. Compared with my last draft, I've removed the things I had added on my own:
- uploading resume files
- running `--llm` from the web
- background build runs
- CodeMirror, TanStack Table and trafilatura
- the build's `--export` flag
- separate keyword-editing forms

## My calls (correct any of these)

- **Frontend:** Vite + React + TypeScript, Tailwind + shadcn/ui (the shadcn MCP is configured), TanStack Query for
  server state, React Router. Geist is self-hosted. Blue-600 primary `#2563eb` (from your uncommitted theme), with
  light and dark modes switching with no reload.
- **Backend:** a Flask app factory with blueprints, plain SQLAlchemy 2.0 + psycopg 3, and Alembic. Waitress serves
  the API and the built frontend on `127.0.0.1:8000`.
- **Page reading:** `httpx` + `BeautifulSoup`. OCR: `pytesseract`.
- **Postgres 18 in `docker-compose.yml`**, bound to `127.0.0.1:5433`, in a named volume outside the repo.
  `DATABASE_URL` goes in `.env`. API keys stay in `.env`, and the source resumes stay in `reference material/`.
- **The keyword dictionary and status overrides** live in the DB and are edited in Settings as JSON (one shared
  JSON editor). `components/keywords.json` stays in the repo as the seed and export target.
- **Match's Markdown draft is dropped.** You add library parts straight into a job's resume instead.
- **Rebuild and Estimate** stay as they are today: synchronous buttons that show the output. `--llm` stays a CLI
  command.
- **The resume you sent** is a saved version marked "sent", with its date.
- **Streamlit is removed at the end.**
- **Git:** first I commit your current uncommitted changes on `saved-resumes-and-nvidia`, then branch `web-app` and
  commit after each milestone.
- **You run:** `sudo apt install tesseract-ocr-heb`. Until then, screenshots are read in English only and the app
  says so.
- **Not included:** auth, hosting, a Hebrew interface, changes to generation or fact-checking, reordering bullets.
- **Safety:**
  - The API binds to 127.0.0.1, checks `Host`/`Origin`, and accepts only JSON or multipart bodies.
  - The fetcher allows only public http(s) URLs, times out after 10 s, and stops at 3 MB.
  - Personal data stays out of the repo.

## Reusable building blocks

**Backend:**
- **`backend/store.py`:** the only module that talks to the DB. It has small functions per table (`get_profile`,
  `save_profile`, `list_parts(filters, page)`, `get_job`, `save_job`, …). It caches the parts, compiled keywords
  and profile, checking a `revision` counter once per request.
- **`backend/resumes.py`:** one function, `job_resume(job)`. It generates the resume (or retargets the base
  version), applies the job's edits, and returns it with `matched`/`gaps`. Every job endpoint uses it.
- **`backend/postings.py`:** small, independent functions: `normalize_url`, `fetch_posting`, `parse_jsonld`,
  `parse_linkedin`, `guess_fields`, `ocr_image`, `find_duplicates`.
- **`store.PgCache`:** the same interface as `JsonlCache`, so `llm.py` stays unchanged.

**Frontend (`src/components/`):** each one is generic, takes data through props, and has no page logic.

| Component | Used by |
|---|---|
| `ResumePaper` (+ `editable` prop) | the job workspace, version previews, the Resumes drawer, Similar |
| `StatusBadge`, `KeywordChips` (matched/gap variants, clickable) | the workspace, Parts, Library tab, Similar, Keywords |
| `DataTable` (shadcn Table + server pagination + row click) | Jobs, Resumes, Parts, Keywords |
| `FilterBar` (search + multi-select facets) | Jobs, Resumes, Parts, Keywords, Library tab |
| `SidePanel` (tabs; a drawer below 1024 px) and `DetailDrawer` | the workspace; Parts, Keywords and Resumes details |
| `PartCard` (text, chips, status, one action) | Library tab, Alternatives, Rewrite results, Similar |
| `PasteDropzone` (text + Ctrl+V image + drag → OCR) | the Add-job dialog, the posting sheet |
| `JsonEditor` (textarea + parse/validation errors) | Profile raw JSON, status overrides, keyword dictionary |
| `InlineEdit`, `ConfirmDialog`, `MetricCard`, `EmptyState` | everywhere |
| `useJob`, `useParts`… (TanStack Query hooks in `src/api/`) | the pages |

## Data model (Postgres)

| Table | Holds |
|---|---|
| `profile` (singleton) and `profile_versions` | `data jsonb`; each save adds a version (replaces `profile/backups/`) |
| `parts` | the CSV columns, list columns as `text[]`, `position` (CSV order, for parity) |
| `custom_parts`, `retired_parts` | what `custom_parts.json` holds |
| `keywords`, `keyword_index` | the dictionary and the computed index |
| `settings` | key → `jsonb`: `generate_defaults`, `status_overrides`, `llm_provider`, `revision`, `built_at` |
| `llm_cache` | `key`, `value jsonb` |
| `jobs` | `title`, `company`, `location`, `posting`, `notes`, `contacts jsonb`, `options jsonb`, `edits jsonb`, `added jsonb`, `removed jsonb`, `base_version_id`, `sent_version_id`, `sent_at`, timestamps |
| `job_links` | `job_id`, `url`, `normalized_url` (unique), `host` |
| `resume_versions` | `id` = `repository.resume_id()`, `job_id`, `saved_at`, `title`, `posting`, `posting_keywords text[]`, `resume jsonb` |

## Changes to `tools/`: file I/O moves to `store`, logic stays

- **`library.py`:** `_store` becomes a pure `record_part(custom, rows, part, retire)`; `store` saves the result.
- **`repository.py`:** keep `resume_id`, `suggest` and `retarget`; save/load/delete move into `store`.
- **`profile_edit.py`:** keep `validate_profile`, `blank_like` and `entry_title`. Remove the pandas table helpers
  and the file `save_profile`.
- **`generate.py`:** add `apply_changes(resume, *, edits, added, removed, keywords)`, which wraps `apply_edits`.
- **`build_components.py`:** `main` reads its inputs from Postgres and writes `parts` and `keyword_index` through
  `store`. The logic in between is unchanged.
- **`backend/cli.py`:** `flask import-files` (one-time; refuses on a non-empty DB) and
  `flask export-files --out DIR` (the same file formats).

## Reading a posting

Each step is a separate, offline-tested function:
1. `normalize_url` strips tracking parameters and turns LinkedIn URLs into `linkedin.com/jobs/view/<id>`.
2. `fetch_posting` tries these in order:
   - The LinkedIn adapter (LinkedIn's public job page for logged-out visitors).
   - The job data many sites embed (JSON-LD `JobPosting`).
   - Meta tags plus the text of `<main>` or `<article>`.
   - It returns `{text, title, company, location, sure: {field: bool}, complete}`. `complete` is false for short
     text or when only the last step found anything.
3. `guess_fields(text)` handles pasted text and OCR output: the title from the first line; company and location
   from labels in English or Hebrew, "at X", and a list of Israeli cities. Every guess is marked unsure.
4. `ocr_image` reads `heb+eng`, falling back to `eng`.
5. `find_duplicates` finds the same normalized URL, or posting text at least 80% similar (Jaccard over 5-word
   shingles).
- I'll add AllJobs and Drushim adapters only if the generic path falls short on real links you give me.

## API (JSON, `/api`)

- **meta**
  - `GET /meta`: counts, which providers have keys, whether a rebuild is needed, the OCR languages.
- **postings**
  - `POST /postings/fetch` `{url}`, `POST /postings/ocr` (image), `POST /postings/guess` `{text}`. Each response
    includes duplicates.
- **jobs**
  - `GET /jobs?q&sent`, `POST /jobs`, `GET/PATCH/DELETE /jobs/:id`. `GET` includes `job_resume`.
  - `POST /jobs/:id/links` (409 points to the job that already has the link), `DELETE /jobs/:id/links/:lid`.
- **editing**
  - `GET /jobs/:id/slots/:slot/alternatives`.
  - `PUT /jobs/:id/slots/:slot` `{label, text, source, status, save: resume|library|replace, verified}`.
  - `DELETE /jobs/:id/slots/:slot` (revert), `POST /jobs/:id/slots/:slot/remove`.
  - `POST /jobs/:id/bullets` `{entity, part_id}`.
- **llm**
  - `POST /jobs/:id/slots/:slot/rewrite`, `POST /jobs/:id/summary/write`. The posting and contact details are never
    sent, as today.
- **library for a job**
  - `GET /jobs/:id/parts?…` (`rank_parts`), `GET /jobs/:id/similar` (`suggest`).
- **versions**
  - `POST /jobs/:id/versions`, `GET /versions?q&sent&job`, `GET/DELETE /versions/:id`.
  - `GET /versions/:id/download?format=docx|md`.
  - `GET /jobs/:id/download?format=` saves a version too, as today.
  - `PUT /jobs/:id/sent` `{version_id|null}`, `POST /jobs/:id/base` `{version_id|null}`.
- **library**
  - `GET /parts?…&page`, `GET /parts/:id`, `GET /keywords`.
- **profile**
  - `GET/PUT /profile`. `PUT` returns 409 if a newer version was saved in the meantime.
  - `POST /profile/validate`, `GET /profile/versions`, `POST /profile/versions/:id/restore`.
- **settings**
  - `GET/PUT /settings`, `GET/PUT /settings/json/:key` (`status_overrides`, `keywords`).
  - `POST /rebuild` `{estimate: bool}` returns the output.

## UX design

**Add-job dialog** (your reference screenshots, in English):

```
┌ Found a job? Let's add it 👍                                              ✕ ┐
│ ┌ Job link ─────────────────────────────────────────────────────────────┐   │
│ │ LinkedIn, AllJobs, Drushim or a company site: the job page itself      │   │
│ │ [ https://www.linkedin.com/jobs/view/…                 ] [Continue →]  │   │
│ └────────────────────────────────────────────────────────────────────────┘   │
│ ─────────────────────────────── or ───────────────────────────────           │
│ [ ✉  Paste text or a screenshot → ]                                          │
└──────────────────────────────────────────────────────────────────────────────┘
                 ↓
┌ ① Posting ── [ https://…/jobs/view/123 ] [↻ Reload] [⧉ Open beside] ────────┐
│ ⚠ We couldn't read the whole posting… copy it from the page beside and paste │ (only when incomplete)
│ ┆ PasteDropzone: paste text or a screenshot (Ctrl+V), or drag an image in ┆  │
├ ② Fill in what we're not sure about ─────────────────────────────────────────┤
│ Job title * [      ]   Company (if known) [      ]   Location (if known) [ ] │
│ ⓘ Looks like "Backend Engineer · Wix" (added 3 Nov). [Open it] [Add link to it] [Keep both] │
│                                                         [Cancel] [Add job]  │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **Jobs:**
  - Three `MetricCard`s: Jobs, Resume sent, Waiting for a resume.
  - A `FilterBar` (search, Sent / Not sent).
  - A `DataTable`: title and company, location, link-site icons, coverage %, resume state ("2 versions" or
    "Sent 12 Nov"), last edited.
  - With no jobs yet, an `EmptyState` holds the link box.
- **Job workspace:**
  - **Header:** title, company and location edited in place (`InlineEdit`). Link chips, with +link.
  - **Posting sheet:** the posting text, with "Re-fetch".
  - **Options popover:** allow unconfirmed/unreviewed, bullets, projects, skills per category, "Make defaults".
  - **Coverage bar:** `KeywordChips`; clicking a gap opens the Library tab filtered to that keyword.
  - **Versions menu:** view, download, mark sent, start from, delete. Plus Save version and Download.
  - **`ResumePaper` in editable mode:** hover tools (edit, swap, remove), "edited" markers, inline status tags,
    "+ Add bullet" per entry.
  - **`SidePanel` tabs:**
    - **Details:** sent version, notes saved as you type, contacts with mailto/tel, links.
    - **Edit:** fields with live keyword hits; alternatives and AI rewrites shown as `PartCard`s; one Apply button
      with a "Save to" choice (this resume / new library part / replace the original) and "Mark verified"; Revert.
    - **Library:** ranked parts as `PartCard`s, each with "Add to <entry>", "Use as summary" or "Copy".
    - **Similar:** saved versions from other jobs, with preview and "Start from this".
- **Resumes:**
  - A `DataTable` of all versions: saved, job (linked), link site, sent ✓.
  - A `DetailDrawer` with `ResumePaper`, download, "Open job" and "Open link". This completes resume → job →
    posting → link.
- **Parts and Keywords:** `FilterBar`, `DataTable` (server-paged, no row cap), `DetailDrawer`. Keywords adds
  `MetricCard`s.
- **Profile:**
  - A section list with problem dots.
  - Forms built from one recursive `ProfileField` renderer that follows today's `ProfileEditor` rules. It has two
    special cases:
    - a facts list with a verified/unconfirmed toggle and automatic ids
    - flat record lists shown as an editable table
  - Raw `JsonEditor` tab.
  - A sticky save bar with live validation; it warns before you leave with unsaved changes.
  - A version list with Restore.
- **Settings:**
  - Resume defaults and the default AI provider (with whether each key is set).
  - Rebuild and Estimate, with their output.
  - `JsonEditor`s for status overrides and the keyword dictionary.
  - A "Rebuild needed" banner (app-wide) when the profile or dictionary changed after the last build.

When I build the frontend I'll use the `frontend-design` skill and the shadcn MCP. `ResumePaper` keeps today's look:
Calibri/Carlito, ruled headings, a white sheet in both themes.

## Milestones (a commit on `web-app` after each)

0. **The CLAUDE.md directive.** Commit the current uncommitted work; branch `web-app`.
1. **DB foundation.** docker-compose, models, Alembic, `store.py`, `PgCache`, import/export, store tests.
2. **`tools/` refactor.** `apply_changes`, the DB-backed build, updated tests.
3. **`postings.py`**, with fixture and OCR tests.
4. **Flask API**, with the security checks and API tests.
5. **Frontend shell and shared components.**
6. **Jobs list and the Add-job dialog.**
7. **Job workspace.**
8. **Resumes page.**
9. **Parts and Keywords.**
10. **Profile.**
11. **Settings.**
12. **Remove Streamlit.** Update the README, `.env.example`, `requirements.txt` (add flask, sqlalchemy,
    psycopg[binary], alembic, waitress, httpx, beautifulsoup4, pytesseract; remove streamlit and
    streamlit-shadcn-ui) and `.gitignore`.

`make dev` runs Flask on :5000 and Vite on :5173 (proxying `/api`). `make serve` builds the frontend and runs
waitress on :8000.

## Verification

1. **Round trip:** `flask import-files`, then `flask export-files --out <scratch>`; diff the output against
   `components/` and `profile/`.
2. **Parity:** for 3 postings (English, Hebrew, mixed), the old file-based path and `GET /api/jobs/:id` give the same
   `to_markdown`.
3. **Tests:**
   - `.venv/bin/python -m pytest -q`: the logic tests unchanged, plus tests for store, API, `apply_changes`,
     duplicates, the posting adapters (with fixtures) and OCR (generated images; Hebrew skipped until the language
     pack is installed). DB tests skip with a hint when the DB is down.
   - `npm --prefix frontend run typecheck && npm --prefix frontend test && npm --prefix frontend run build`.
4. **Real links:** I'll ask you for 2–3 live links (LinkedIn, AllJobs, Drushim).
5. **In the browser with Playwright MCP**, on `make serve`:
   1. Add a job by link, and another by screenshot.
   2. Add a duplicate link; the dialog points to the existing job.
   3. Edit, swap and add bullets; the edits are still there after a reload.
   4. Save a version and mark it sent; it shows on Resumes.
   5. Add notes and a contact.
   6. Use "Start from this" in Similar.
   7. Parts paging.
   8. Save and restore the profile.
   9. Rebuild.
   10. Dark mode switches with no reload, and Hebrew reads right to left.
   11. Screenshot each page.
6. **Network check:** `ss -ltnp` shows the app and the DB bound only to 127.0.0.1.
