# Profile page redesign: easy to add to, easy to review

## Context

The Profile page (`frontend/src/pages/ProfilePage.tsx`) is drawn generically from the profile JSON's shape
(`features/profile/ProfileField.tsx`). Labels are raw keys (`startDate`, `positionVariants`, `he`), entries are
collapsed cards showing only a name and a fact count, and "Add an entry" copies the first entry's blanks without an
id, so a new job can't be saved until you invent ids by hand. Lior wants the page to be convenient for **adding new
data** (whole new entries, small additions like one fact or skill, and pasting text for the AI to draft from) and
for **reviewing what's already there**. They chose a **list + detail** layout.

Outcome: a page where every entry is listed with its title, place, years and how many facts still need checking;
selecting one shows it readable and editable in place; adding a job, a fact or a skill takes one short step; pasted
text becomes proposed additions you tick through; changes save on their own.

## Decisions (theirs)
- Input modes: all three — whole new entries, small additions, paste text → AI drafts.
- Review layout: list + detail (list of entries grouped by section on the left, the selected one editable on the right).

## Approaches considered
1. **Section field map over the existing renderer (chosen, builder's call — Lior handed over the how).** A config
   per section names fields, plain labels, required/headline fields and what folds under "More details". One
   `EntryDetail` draws any entry from it; keys not in the map fall back to today's `ProfileField` under More
   details, so nothing in the JSON is hidden or lost.
2. Polish the generic renderer only (labels + layout): least code, but adding stays "copy blanks", and it can't
   know required fields.
3. Hand-written form per section: most tailored, but five near-copies (against CLAUDE.md's "shared building blocks").

## Goals / non-goals / anti-goals
- Goals: list + detail review; guided add per section with ids made automatically; one-line fact adds; skill add
  from the search box; AI draft from pasted text with per-item accept; autosave with undo for deletes and bulk adds.
- Non-goals: reordering entries by drag; changing the profile JSON format; changes to the resume generator.
- Anti-goals: any field silently disappearing from the UI or the JSON; ids changing after creation (parts reference
  fact ids via `profile_facts`); AI additions entering the profile without the user ticking them (the tick is the
  real gate: once added, even an *unconfirmed* fact counts as true for the parts check, since `factsheet`,
  `tools/llm.py:496`, is status-free); the profile's contact details sent to the AI.

## Design

### Layout (`ProfilePage`)
- Header: title, save status ("Saving…" / "All changes saved" / "Not saved: N problems" — click lists them, each
  problem that maps to an entry selects it), actions **Add from text** (Sparkles), **History**, **Edit as JSON**
  (toggle; the existing `JsonEditor` path, autosaving when valid).
- Left list (~280px), grouped: **About you** (Basics, Languages) · **Work** · **Military** · **Education** ·
  **Certificates** · **Projects** (each with count and a `+` button) · **Skills** (one row: skills + soft skills) ·
  **More** (Target tracks, Assessments, Notes & decisions = `meta`, and any unknown top-level section).
- Entry row: headline (e.g. "QA Engineer") + secondary line ("Acme · 2024 – Present"), a warn badge "2 to check" when
  it has unconfirmed facts, and the existing red problem dot.
- Right pane: the selected item. Selection lives in the URL (`?item=work:dell`, `?item=basics`, `?item=skills`) so
  reload/back work. Below `md`, the list is full width and selecting shows the detail with a "← All sections" back link.
- `$schema`, `skills`, `softSkills` stay out of the list (today's `HIDDEN`, `ProfilePage.tsx:23`); `skillInventory`
  is the Skills row, which shows `SkillsEditor` (it writes `skills` and `softSkills` too).

### Entry detail (`EntryDetail`, driven by the section config)
- Header: headline fields as large `InlineEdit`s, years row (start year, end year + "Present" checkbox → `"Present"`),
  a menu with **Delete entry** (`ConfirmDialog`, then Undo toast).
- **Facts** (main block, `FactList`): each fact = status chip (✓ verified / ? unconfirmed, click toggles) + text
  (`InlineEdit multiline`, required) + delete on hover (Undo toast). An "Add a fact" box at the end: Enter adds a
  *verified* fact (as today) and keeps focus; pasting several lines adds one fact per line. New fact ids
  `${entryId}.fact${n}` (existing logic in `FactsEditor.add`, moved into lib).
- **Details**: the section's other mapped fields with plain labels, via `ProfileField` (given the friendly label).
- **More details** (collapsed `Collapsible`): rarely used mapped fields (aliases, highlights, date note, variants),
  **Hebrew** (`he.*` fields, labelled "X (Hebrew)", `dir="rtl"`; military's `he.facts` is a list of plain strings and
  stays a one-per-line list, not kept in step with the English facts, as today), then every unmapped key via `ProfileField` with a
  humanized label (`startDate` → "Start date"). A mapped field missing from an entry shows empty; it is written only
  once edited.
- Education adds a **Courses** block: `coursesDetailed` with the existing `TableEditor` (export it from ProfileField).
- Basics, Languages, Target tracks, Assessments, Meta: the same detail pane with mapped fields where defined
  (Basics: name, headline=`label`, email, phone, city, country code, summary, profiles table; Languages: table), else
  the generic `ProfileField`.

### Section config (`frontend/src/lib/profileSections.ts`)
Per section: `title`, `singular` ("job"), `group`, `headline(e)` (title + secondary), `fields` = ordered
`{ key, label, kind: 'text'|'long'|'year'|'list'|'number'|'bool'|'table', required?, more? }`.
- **Required** (non-empty; the add form and `validate_profile` enforce them) — the headline the generator prints:
  work: `position` "Title", `name` "Company"; military: `unit`, `position` "Role"; education: `institution`,
  `studyType` "Degree", `area` "Field of study"; certificates: `name`; projects: `name`; languages: `language`, `fluency`.
- **Template** (must exist, may be empty) — every other key read with `[]` by `factsheet`/`verified_facts_sheet`
  (`tools/llm.py:505-524, 562-563`) and `generate.py`: work/military `startDate`, `endDate`; education
  `specialization`, `score`, `honors` (list), `coursesDetailed` (list of `{name, grade}`), `startDate`, `endDate`;
  certificates `issuer`, `date`, `type`, `note`; projects `type`. Every new entry (form, empty section, `applyDraft`)
  gets these, and `validate_profile` reports any that are missing. All current entries have them (checked).
- Facts are detected by key **and** shape (`facts` = list of objects), so `he.facts` (strings) isn't a `FactList`.
Dates are years as stored today (`"2024"`, `"Present"`); no month format is introduced.

### Adding a whole entry (`NewEntryForm`)
- `+` on a group opens "New job / project / degree / certificate / military service" in the detail pane: required +
  main fields, years, and a facts box (one per line). **Add** is disabled until required fields are filled.
- Id: slug of the main name field (lowercase ASCII, non-alnum → `_`, e.g. `acme_ltd`), made unique across all entry
  ids (`_2`…); falls back to `${section}_${n}` when the slug is empty (Hebrew names). Never shown, never changed.
- The new entry = the section's template keys blank, merged with `blankLike(first entry of the section)` (today's
  shape) when there is one; then the typed values; plus `facts`.
- Where it goes: work, military, education by `startDate` and certificates by `date`, newest first (the resume lists
  these in profile order); projects (ordered by relevance on the resume, `generate.py:184-191`) and entries without
  a year go first.

### Small additions
- Facts: the "Add a fact" box above, on every entry.
- Skills: `SkillsEditor`'s "Find a skill" box — when nothing matches what you typed, it shows
  "Add “X” to [category ▾]" (tier `evidenced`, like the per-category add). Per-category add fields stay.

### Add from text (AI draft)
- Detail pane "Add from text": textarea, `ProviderSelect` (reused), a note "This text is sent to <provider>", **Draft**.
- Backend `POST /api/profile/draft {text, provider}` (in `backend/api/profile.py`). Move `_llm` from
  `backend/api/jobs.py:102` to `backend/api/__init__.py` to share it, and update the three tests that patch
  `jobs_api.make_client` (`tests/test_api.py:225,234,362`) to patch it where `_llm` now looks it up. Text over
  20,000 chars → 400.
- Before sending, the server removes the profile's own contact values from the text (`basics` name, email, phone,
  each `profiles[].url`/`username`, and the `he` name), case-insensitively.
- `tools/llm.py: draft_profile_additions(client, profile, text, cache)` via `call_json` with a JSON schema (no array
  length limits, per the note in llm.py). Sends only the cleaned text and an outline: each entry's id, section,
  headline, years, aliases and fact texts, skill names by category, and `meta.rejectedClaims` texts — never other
  `basics` fields. Prompt: only claims stated in the text, one atomic fact each, no embellishment; facts in
  **English** like the rest of the profile (translate Hebrew text), and a new entry from Hebrew text also gets
  `he.name`/`he.position`; attach to an existing entry id when it matches (name/aliases), else propose a new entry
  with that section's required fields; skip what's already there and anything matching a rejected claim. Cached
  with `store.PgCache()` like `rewrite_part`.
- Reply `{facts: [{entity, text}], entries: [{section, fields, facts: [text]}], skills: [{name, category}]}`. The
  endpoint drops facts for unknown entity ids, facts equal (case/space-insensitive) to existing ones or to a rejected
  claim's text, skills already in `skillInventory`, and entries of unknown sections or missing required fields.
- Review list: groups "New facts for existing entries" (under the entry's headline), "New entries", "New skills";
  each item has a checkbox (on), editable text, and for facts a status toggle defaulting to **unconfirmed**
  (pasted resumes are where embellishments came from) with "Mark all verified"; skills default tier **listed**.
  **Add selected (N)** applies them with a pure `applyDraft(profile, accepted)` (ids, insert order, `syncSkills`),
  then an Undo toast and the list jumps to the first new item.

### Saving (autosave)
- `useProfileDraft` hook (`features/profile/useProfileDraft.ts`): holds `draft`, `base`, `status`, `problems`.
  `update(next)` sets the draft and schedules a save 800 ms after the last change; saves run one at a time (the
  latest draft wins) with `PUT /profile {data, base_version_id}`; success sets `base` to the returned id without
  replacing a draft the user changed meanwhile. 400 → keep the draft, show its `problems` (from `ApiError.data`),
  retry on the next change. 409 → existing "saved elsewhere · Reload" toast. Leaving with an unsaved/invalid draft
  keeps today's `useBlocker` + `beforeunload` warning; a pending save is flushed on leave.
- Undo (deletes, bulk adds): `update(previous draft)`.
- History stays meaningful within the 50-version cap (`KEEP_PROFILE_VERSIONS`):
  `store.save_profile(..., merge_within=timedelta(minutes=10))`, passed by `PUT /profile` only. After inserting the
  new version, delete the base version if **both it and the version before it** were saved less than 10 minutes ago.
  Result: a checkpoint at least every ~10 minutes of continuous editing, plus the newest; the version from before a
  session always survives. Ids stay increasing, so the 409 check still works; no schema change. History drawer unchanged.
- `validate_profile` (`tools/profile_edit.py`) also reports empty required fields and missing template keys per
  section (lists above), so a save can't produce a profile the generator or the rebuild crashes on.

### What stays
`SkillsEditor`/`PillPanel` (plus the add-from-search), `JsonEditor`, the History drawer and restore, the validate
messages, `syncSkills`, `blankLike`, `entryTitle`, `problemSections`, `InlineEdit`, `Segmented`, `ConfirmDialog`.

### Calls made without asking (check these)
Facts added by hand default to verified, AI-drafted ones to unconfirmed and AI skills to `listed`; drafted facts are
English; contact values are stripped from pasted text; rejected claims are skipped; history keeps a checkpoint per
~10 minutes of editing; new jobs are placed by year; Meta shows as "Notes & decisions" under More.

### Left to the builder
Exact spacing/visuals within the app's existing look (shadcn + Tailwind tokens: `bg-card`, `text-muted-foreground`,
`bg-ok/15`, `bg-warn/15`, `text-bad`); the prompt wording; component split beyond the files named; whether problems
show inline at the field.

## Implementation steps
1. Save this design as `docs/superpowers/specs/2026-12-08-profile-redesign-design.md`.
2. Backend (TDD): required fields + template keys in `validate_profile` (`tests/test_profile_edit.py`; also check
   `tests/profile_fixture.py` still passes); `merge_within` in `store.save_profile` (`tests/test_store.py`: burst
   keeps a checkpoint per 10 minutes and the pre-session version); move `_llm` + fix the three tests;
   `draft_profile_additions` + `POST /profile/draft` with contact stripping and filtering (`tests/test_llm.py`,
   `tests/test_api.py`, using `tests/fake_llm.py`; assert contact values never reach the fake client's calls).
3. Frontend lib (TDD in `frontend/src/lib/lib.test.tsx`): `profileSections.ts` (config, templates, `fieldLabel`
   humanizer, `headline`), `newEntryId`, `newFactId`, `insertEntry` (placement rules), `applyDraft`, `unconfirmedCount`.
4. Frontend components in `frontend/src/features/profile/`: `useProfileDraft.ts`, `ProfileList.tsx`,
   `EntryDetail.tsx`, `FactList.tsx`, `YearsField.tsx`, `NewEntryForm.tsx`, `DraftFromText.tsx`; refactor
   `ProfileField.tsx` (export `TableEditor`, use `FactList` for nested facts, humanized labels, facts detected by key
   not label); `SkillsEditor.tsx` add-from-search; rewrite `pages/ProfilePage.tsx` as layout + wiring.
5. README "Profile" bullet updated.

## Verification
- `make test` (pytest, `tsc -b` + vite build, vitest) and `npm --prefix frontend run lint`.
- Before manual testing on the real DB, back up: `.venv/bin/flask --app backend export-files --out <scratchpad>`;
  restore afterwards from History if needed.
- `make dev`, then with Playwright at desktop and phone widths: add a job via the form (check the JSON: slug id,
  `fact1` ids, inserted by year); paste two lines into "Add a fact"; toggle a status; delete a fact → Undo; add a
  skill from the search box; Add from text with a short paragraph (needs a provider key) → tick some → Add selected;
  confirm one History version for the burst; Edit as JSON round-trip; open an existing job and check its resume
  still generates and the new job shows.
