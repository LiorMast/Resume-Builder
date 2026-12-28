# Batch Apply Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tick postings in the job feed, press Send, and walk away: the app builds and sends each resume in turn, and a docked window shows where every job is and what is stuck.

**Architecture:** A ticked posting becomes a tracked job with an application in the existing send queue, marked with a batch number and a turn. The runner builds the resume as its first step; the worker keeps going on its own (hung steps, a busy browser, restarts). The window is drawn from the applications list the app already polls.

**Tech Stack:** Python 3.14, Flask, SQLAlchemy, Alembic, Postgres 18, Playwright (sync); React 19, TypeScript, TanStack Query, Tailwind 4, Radix, Base UI, vitest.

**Spec:** `docs/superpowers/specs/2026-12-28-batch-apply-design.md`

## Global Constraints

- One application at a time; no new status; no new dependency.
- The rules on when an application stops for you don't change. What may have been sent is never sent again on its own.
- Turns: 0 by hand, 1 batch, 2 the batch's LinkedIn postings, 3 second try. A hung step: amber at 5 minutes, ended at 10.
- Work on a branch in its own worktree, with the main folder's Python by its full path in place of `.venv/bin/python` below, and `npm --prefix frontend ci` once. The main folder has uncommitted changes that aren't part of this (`README.md`, `backend/feed/*`, `tests/test_feed.py`, `tools/titles.py`): never stage, stash or change them.
- Never send a real application, and never touch the `resume_builder` database: don't run `make db`, `make serve` or `make test` (each migrates it), nor the app without `DATABASE_URL` set to a database of your own.
- Tests stay off the shared test database, whose tables lack the new columns: they run on databases named `resume_builder_test_batch_*` (`tests/test_api.py` checks that the name contains `resume_builder_test`). `suite.sh`, in this plan's workspace under `.superpowers/sdd/`, knows them. Run it from the worktree's root:
  - `suite.sh py ARGS…`: pytest with ARGS, while working.
  - `suite.sh newdb`: empties the test databases; needed after a change to `backend/db.py`.
  - `suite.sh`: **the whole suite** (before each commit), about 80 s. The browser tests are shared out over nine processes, beside the apply tests, the rest and the frontend's. Build the frontend first when it changed (`npm --prefix frontend run build`: the PDF tests print from it).
- Style: 120 columns, `from __future__ import annotations`, docstrings in plain words that say why. Interface copy in sentence case.
- Commits end with the attribution line from the session's instructions.

## Review Focus

1. **The app's own error in one job** (the database blips, a bug) should fail that job, or make it "Check if sent" if it was being sent, and the next one runs. (Task 5)
2. **A posting tracked under another board's link** should reuse that job, not apply a second time. (Task 6)
3. **A ticked posting that has left the feed** by the time Send is pressed should be left out by name of the reason, not fail the batch. (Task 6)
4. **Removing a ticked posting from the feed** should untick it, so it isn't sent unseen. (Task 9)
5. **Stop pressed as a job starts**: that job is left to finish, without a second try; the others are cancelled and no error shows. (Task 8)

---

### Task 1: The queue knows batches and turns

**Files:**
- Modify: `backend/apply/model.py`, `backend/db.py` (the `applications` table and its comment), `backend/store.py`
- Create: `backend/migrations/versions/20261228_9b3d5f7a1c24_application_batches.py`
- Test: `tests/test_apply_store.py`, `tests/test_migrations.py`

**Interfaces:**
- Produces:
  - `model.BY_HAND, IN_BATCH, LAST, AGAIN = 0, 1, 2, 3`
  - `applications.batch` (Integer, null), `applications.turn` (SmallInteger, not null, server default 0)
  - `store.create_application(job_id: int, version_id: int | None, *, mode: str, dry_run: bool, recipe: str = "", batch: int | None = None, turn: int = 0) -> dict`
  - `store.next_batch() -> int`: the newest batch's number while it has an application `queued`, `preparing`, `approved` or `submitting`, else one more (1 for the first)

- [ ] **Step 1: Write the failing tests** in `tests/test_apply_store.py`

```python
def _in_queue(title, status="queued", attended=False, **kw):
    job_id, v = _job_and_version(title)
    app = store.create_application(job_id, v, mode="auto", dry_run=False, **kw)
    store.update_application(app["id"], status=status, attended=attended)
    return app["id"]


def test_the_queue_takes_turns():
    again = _in_queue("again", "approved", batch=1, turn=AGAIN)  # last, though you approved it
    linkedin = _in_queue("linkedin", batch=1, turn=LAST)
    first, second = _in_queue("first", batch=1, turn=IN_BATCH), _in_queue("second", batch=1, turn=IN_BATCH)
    by_hand = _in_queue("by hand")
    approved = _in_queue("approved", "approved", batch=1, turn=IN_BATCH)
    here = _in_queue("here", attended=True, batch=1, turn=LAST)
    assert [store.claim_application()["id"] for _ in range(7)] == [here, approved, by_hand, first, second, linkedin,
                                                                   again]


def test_a_batch_is_joined_while_it_has_work_left():
    assert store.next_batch() == 1
    a = _in_queue("a", batch=1, turn=IN_BATCH)
    _in_queue("b", "review", batch=1, turn=IN_BATCH)  # waits for you: no work of the app's
    for status, number in (("queued", 1), ("preparing", 1), ("approved", 1), ("submitting", 1), ("submitted", 2),
                           ("failed", 2)):
        store.update_application(a, status=status)
        assert store.next_batch() == number, status


def test_a_batch_application_starts_without_a_version():
    app = store.create_application(store.create_job(title="Dev"), None, mode="auto", dry_run=False, batch=3, turn=LAST)
    assert (app["version_id"], app["batch"], app["turn"]) == (None, 3, LAST)
    assert store.list_applications()[0]["batch"] == 3
```

  In `tests/test_migrations.py`, `test_the_batch_migration_adds_its_columns_and_takes_them_away`, written like the diagnosis one, for `{"batch", "turn"}`; after `upgrade()` an application made before it has `turn == 0` and `batch is None`.

- [ ] **Step 2: Run them** — `… pytest -q tests/test_apply_store.py tests/test_migrations.py`. Expected: ImportError for `AGAIN`.
- [ ] **Step 3: Implement.** Revision `9b3d5f7a1c24`, down revision `e61b0d58c9a4`. `claim_application` orders by: attended first; then approved with `turn < AGAIN`; then `turn`; then `id`. Update its docstring.
- [ ] **Step 4: Run them again.** Expected: PASS (after creating the test databases anew).
- [ ] **Step 5: Run the whole suite, commit** `The send queue knows batches and turns`.

---

### Task 2: A resume can be built and saved outside a request

**Files:**
- Modify: `backend/resumes.py`, `backend/api/versions.py`, `backend/api/applications.py`, `backend/api/jobs.py` (`name_title`)
- Test: `tests/test_resumes.py` (new)

**Interfaces:**
- Produces, in `backend/resumes.py`:
  - `save(job: dict, resume: dict) -> dict`: what `api.versions._save` does now; `_save` goes, its callers use this
  - `name_title(job: dict, client) -> None`: asks the AI for the title and keeps it for the job, the default when it finds none (the body of the route, which keeps its `title_unclear` check and `llm_call`)
  - `build(job: dict, client) -> dict`: the job's resume as it stands, saved; returns the full version (`store.get_version`)

- [ ] **Step 1: Write the failing tests** in `tests/test_resumes.py`, with `client`, `_job`, `_bullets` from `tests.test_api` and `UNCLEAR` for an unclear title

```python
def test_build_saves_the_resume_the_job_page_shows(client):
    view = _job(client)
    version = resumes.build(store.get_job(view["job"]["id"]), None)
    assert version["resume"]["title"] == view["resume"]["title"] == "Backend Engineer"
    assert [b["text"] for b in _bullets(version)] == [b["text"] for b in _bullets(view)] != []
    assert store.list_jobs()[0]["coverage"] == resumes.coverage(version["resume"])


def test_build_names_an_unclear_title(client):
    job = store.get_job(_job(client, title=UNCLEAR)["job"]["id"])
    assert resumes.build(job, FakeClient([{"title": "Backend Developer"}]))["title"] == "Backend Developer"
    assert store.get_job(job["id"])["headline"] == "Backend Developer"


@pytest.mark.parametrize("ai", [None, FakeClient([])])  # not set up; no reply
def test_build_goes_on_with_the_default_title(client, ai):
    job = store.get_job(_job(client, title=UNCLEAR)["job"]["id"])
    assert resumes.build(job, ai)["title"] == "Support Engineer"
    assert store.get_job(job["id"])["headline"] == ""  # the job page asks again
```

  And `test_build_uses_every_linked_short_version`: link one short through `POST /api/jobs/<id>/shorts` (as `tests/test_api.py:553` does), build, and find its text in the version's bullets.

- [ ] **Step 2: Run them.** Expected: FAIL, `resumes` has no `build`.
- [ ] **Step 3: Implement.** `build` catches any exception of the AI call and logs it; it reads the job again after naming the title; `short` is every slot of `shorts_for`; it stores the coverage with `store.set_coverage`.
- [ ] **Step 4: Run them with** `tests/test_api.py tests/test_apply_api.py`. Expected: PASS, no other test changed.
- [ ] **Step 5: Run the whole suite, commit** `Building and saving a resume no longer needs a request`.

---

### Task 3: The runner builds the resume, and a failed batch job gets one more try

**Files:**
- Modify: `backend/apply/runner.py`, `backend/apply/sites/__init__.py`, `backend/api/applications.py` (`_back_in_queue`, `approve`)
- Test: `tests/test_apply_runner.py`, `tests/test_apply_api.py`, `tests/test_apply_sites.py`

**Interfaces:**
- Consumes: Task 1's turns and `create_application`; `resumes.build(job, client)`.
- Produces:
  - `sites.is_careful(key: str) -> bool` (also used by `is_trusted`)
  - `runner.ONE_MORE_TRY = "It failed: one more try once the rest of the batch is done."`
  - `runner.Failure.passing: bool = False`: it may go better later, though there is nothing to diagnose (used by Task 4)
  - `runner.settle(app: dict, failure: Failure) -> None`, `app` as it was claimed
  - test helper `batch_app(turn=IN_BATCH, **fields)` in `tests/test_apply_runner.py`: like `new_app`, with `version_id=None`, `batch=1`; `fields` go through `update_application`; returns the claimed application

- [ ] **Step 1: Write the failing tests** in `tests/test_apply_runner.py`

```python
def once(tmp_path, app, session, recover=None):
    context = ctx(tmp_path, session)
    context.recover = recover
    runner.run(app, context)
    return store.get_application(app["id"])


def test_a_batch_job_builds_its_resume_first(tmp_path):
    app = batch_app()
    got = once(tmp_path, app, FakeSession(KNOWN))
    assert got["status"] == "submitted" and got["version_id"]
    assert store.get_job(app["job_id"])["sent_version_id"] == got["version_id"]
    assert [kind for kind, _ in events(app["id"])] == ["resume", "opened", "submitted"]


def test_an_approved_job_whose_resume_was_deleted_gets_no_new_one(tmp_path):
    got = once(tmp_path, batch_app(status="approved"), FakeSession(KNOWN))
    assert (got["status"], got["error"], got["version_id"]) == ("failed", runner.GONE, None)


def test_a_failed_batch_job_gets_one_more_try_and_is_then_stuck(tmp_path):
    app, broken = batch_app(), dict(fail_on="fill")
    got = once(tmp_path, app, FakeSession(KNOWN, **broken))
    assert (got["status"], got["turn"], got["needs"]) == ("queued", AGAIN, runner.ONE_MORE_TRY)
    assert got["error"] == "the page broke during fill" and ("failed", True) in events(app["id"])
    got = once(tmp_path, store.claim_application(), FakeSession(KNOWN, **broken))
    assert (got["status"], got["turn"], got["needs"]) == ("failed", AGAIN, "") and store.claim_application() is None


def test_the_second_try_can_send_it(tmp_path):
    app = batch_app()
    first = once(tmp_path, app, StartFailed(NO_WINDOW))
    assert first["status"] == "queued" and first["version_id"]
    got = once(tmp_path, store.claim_application(), FakeSession(KNOWN))
    assert (got["status"], got["needs"], got["error"]) == ("submitted", "", "")
    assert got["version_id"] == first["version_id"]


def test_an_approved_job_keeps_its_answers_for_the_second_try(tmp_path):
    answers = [dict(qid="first_name", value="Dana", field="first_name", source="profile", known=True, save="")]
    app = new_app(approved=answers, asked=KNOWN)
    store.update_application(app["id"], batch=1, turn=IN_BATCH)
    got = once(tmp_path, {**app, "batch": 1, "turn": IN_BATCH}, FakeSession(KNOWN, fail_on="fill"))
    assert (got["status"], got["turn"], got["answers"]) == ("approved", AGAIN, answers)


@pytest.mark.parametrize("session, status", [
    (FakeSession(KNOWN, submit_result=""), "unsure"),                  # it may have been sent
    (browser.DeadEnd("This job is no longer posted."), "failed"),      # nothing could work
    (FakeSession(KNOWN, challenges=["code"]), "needs_you"),
])
def test_no_second_try_where_it_cannot_help(tmp_path, session, status):
    got = once(tmp_path, batch_app(), session)
    assert (got["status"], got["turn"]) == (status, IN_BATCH)


def test_a_job_sent_by_hand_gets_no_second_try(tmp_path):
    got = once(tmp_path, new_app(), FakeSession(KNOWN, fail_on="fill"))
    assert (got["status"], got["turn"]) == ("failed", BY_HAND)


@pytest.mark.parametrize("tries, repairs", [([{"kind": "steps"}], 1), ([], 2)])
def test_the_second_try_gets_fixes_only_if_none_were_tried(tmp_path, tries, repairs):
    asked = []
    def recover(app, context, failure):
        asked.append(app["turn"])
        store.update_application(app["id"], diagnosis={"tries": tries})
        return failure
    once(tmp_path, batch_app(), FakeSession(KNOWN, fail_on="fill"), recover)
    once(tmp_path, store.claim_application(), FakeSession(KNOWN, fail_on="fill"), recover)
    assert len(asked) == repairs
```

  Also there: a job without a link ends `failed` with `NO_LINK` and turn 1; with the `careful` fixture, a careful site that breaks while filling ends `failed` whatever its turn. In `tests/test_apply_sites.py`: `is_careful` is true for `linkedin`, false for `comeet`, `generic` and an unknown key. In `tests/test_apply_api.py`: after `/retry` and after `/here`, an application with `batch=1, turn=AGAIN` has turn 0 and still batch 1; after `/approve`, one in review with turn `AGAIN` has turn 0 (you dealt with it, so it goes first), and one with turn `IN_BATCH` keeps it (it still has its second try).

- [ ] **Step 2: Run them.** Expected: FAIL (`version_id` None fails with `GONE`; no `ONE_MORE_TRY`).
- [ ] **Step 3: Implement.**
  - `_Run.start`: with no version, a batch number and claimed status `preparing`, build it inside `timing.step("resume")`, store `version_id`, and add the event `("resume", "Built the resume.")`.
  - `run`: clear `needs` and `error` before the first attempt. Skip `recover` in turn `AGAIN` when `diagnosis["tries"]` isn't empty.
  - `settle`: a second try is due when the turn is `IN_BATCH`, the failure's status is `failed`, it is `passing` or not `explained`, and the application's recipe (read again: the run set it) isn't careful. Then: status `approved` if it was claimed as `submitting`, else `queued`; turn `AGAIN`; needs `ONE_MORE_TRY`; the error kept; the event as for any failure.
- [ ] **Step 4: Run** `tests/test_apply_runner.py tests/test_apply_api.py tests/test_apply_sites.py tests/test_apply_healing.py`. Expected: PASS.
- [ ] **Step 5: Run the whole suite, commit** `A batch job builds its resume first and gets one more try at the end`.

---

### Task 4: The step under way is known, and a hung one is ended

**Files:**
- Modify: `backend/apply/timing.py`, `backend/apply/browser.py`, `backend/apply/worker.py`, `backend/apply/runner.py` (`broke`), `backend/api/applications.py` (`list_applications`)
- Test: `tests/test_apply_timing.py`, `tests/test_apply_worker.py`, `tests/test_apply_runner.py`, `tests/test_apply_browser.py`, `tests/test_apply_api.py`

**Interfaces:**
- Consumes: `Failure.passing`, `AGAIN`, `batch_app`, `once` (Task 3).
- Produces:
  - `timing.Doing`: `step: str`, `seconds: float` (a property, by `timing.clock`), `give_up() -> None`
  - `timing.doing(app_id: int | None = None) -> Doing | None`: the step that application is in, by default the current run's; None between steps
  - `timing.Hung(Exception)`: raised by `step` when it ends, however it ends, after `give_up()`; its text is `The page stopped answering (fill).`
  - `Browser.kill() -> None`: stops the app's own Chrome from any thread; nothing when none runs
  - `worker.STEP_LIMIT = 600`, `worker.BROWSER_STEPS = ("start Chrome", "load page", "read questions", "fill", "next page", "submit", "captcha", "sign in", "picture")`, `worker.end_a_hung_step() -> None`, `worker.doing() -> dict | None` (`{"id", "step", "seconds"}`, whole seconds, for the running application)
  - `GET /api/applications` gains `"doing"`: `worker.doing()`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_apply_timing.py
def test_the_step_under_way_can_be_asked_for(log, clock):
    with timing.run(43):
        assert timing.doing(43) is None
        with timing.step("fill"):
            clock(12)
            assert (timing.doing(43).step, timing.doing().seconds, timing.doing(7)) == ("fill", 12.0, None)
        assert timing.doing(43) is None


@pytest.mark.parametrize("raises", [False, True])  # the freed call may fail, or its error be swallowed
def test_a_step_given_up_on_ends_as_hung(log, raises):
    with timing.run(43), pytest.raises(timing.Hung, match="stopped answering"), timing.step("fill"):
        timing.doing().give_up()
        if raises:
            raise RuntimeError("Target closed")


# tests/test_apply_worker.py
def test_only_a_page_that_hangs_is_ended(monkeypatch):
    now, killed = [0.0], []
    monkeypatch.setattr(timing, "clock", lambda: now[0])
    monkeypatch.setattr(worker, "_current", 43)
    monkeypatch.setattr(worker._browser, "kill", lambda: killed.append(now[0]))
    with timing.run(43):
        with timing.step("Claude's diagnosis"):  # it has a limit of its own
            now[0] += 2 * worker.STEP_LIMIT
            worker.end_a_hung_step()
        with pytest.raises(timing.Hung), timing.step("fill"):
            now[0] += worker.STEP_LIMIT
            worker.end_a_hung_step()
            assert killed == []
            now[0] += 1
            worker.end_a_hung_step()
            worker.end_a_hung_step()
            assert len(killed) == 1 and worker.doing() == {"id": 43, "step": "fill", "seconds": 601}
    assert worker.doing() is None


# tests/test_apply_runner.py
class Hangs(FakeSession):
    """Its page stops answering in `fill` or `submit`, and the worker gives up on it."""
    def __init__(self, during):
        super().__init__(KNOWN)
        self.during = during

    def fill(self, *args):
        super().fill(*args)
        if self.during == "fill":
            timing.doing().give_up()

    def submit(self):
        if self.during == "submit":
            timing.doing().give_up()
        return super().submit()


@pytest.mark.parametrize("during, status, turn", [("fill", "queued", AGAIN), ("submit", "unsure", IN_BATCH)])
def test_a_page_that_hangs_gets_no_fixes(tmp_path, during, status, turn):
    recover = Recover()
    got = once(tmp_path, batch_app(), Hangs(during), recover)
    assert (got["status"], got["turn"], recover.failures) == (status, turn, []) and "stopped answering" in got["error"]
```

  In `tests/test_apply_browser.py` (marker `browser`, a profile in `tmp_path` through `APPLY_BROWSER_DIR`): `test_killing_chrome_frees_a_page_that_never_answers`: hidden `Browser().page(headed=False)`, a `threading.Timer(1, browser.kill)`, then `page.evaluate("() => new Promise(() => {})")` raises a Playwright error within 10 s, and the next `page(headed=False)` works. In `tests/test_apply_api.py`: the list carries `doing` as `worker.doing` gives it (patched), and null when nothing runs.

- [ ] **Step 2: Run them.** Expected: FAIL, `timing` has no `doing`.
- [ ] **Step 3: Implement.** The steps under way are a module dictionary by application id (a diagnosis may run in another thread at the same time). `_beat` calls `end_a_hung_step()` at each beat. `kill` kills `self._session.chrome.process`; the worker's next `page()` already starts Chrome again. Every question the runner asks the page happens inside a step, pictures and evidence too (`picture`), so none can hang unseen. With a fix in use, a page that can't be asked whether it was sent early makes the application `unsure`. `broke` makes `Hung` an explained, `passing` failure, `unsure` if Submit was clicked, as for any crash.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Run the whole suite, commit** `A page that stops answering no longer holds up the queue`.

---

### Task 5: The worker goes on alone

**Files:**
- Modify: `backend/apply/worker.py`, `backend/__main__.py`
- Test: `tests/test_apply_worker.py`, `tests/test_serve.py`

**Interfaces:**
- Consumes: `batch_app` (Task 3).
- Produces: `worker.BUSY_WAIT = 60`, `worker.IDLE_EXIT = 180`; `serve.run` calls `worker.kick()` right after `feed.start_refresh()`.

- [ ] **Step 1: Write the failing tests** in `tests/test_apply_worker.py`

```python
@pytest.fixture
def loop(monkeypatch):
    """Runs the worker's loop until idle, each round being what `rounds` says: run_once's answer, or its error."""
    for name, value in dict(BUSY_WAIT=0, IDLE_EXIT=0, IDLE_SLEEP=0, PAUSE=(0, 0)).items():
        monkeypatch.setattr(worker, name, value)
    looks = []
    monkeypatch.setattr(store, "repair_stale", lambda age: looks.append(age))

    def run(*rounds):
        left = list(rounds)
        def run_once(ctx):
            turn = left.pop(0) if left else False
            if isinstance(turn, Exception):
                raise turn
            return turn
        monkeypatch.setattr(worker, "run_once", run_once)
        worker._loop()
        return left, len(looks)
    return run


def test_the_worker_goes_on_after_a_busy_browser_and_an_error(loop):
    left, looks = loop(BrowserBusy(BUSY), True, RuntimeError("the database went away"), True)
    assert left == [] and looks == 5  # it looks for cut-off jobs in every round


@pytest.mark.parametrize("claimed, after", [("queued", "failed"), ("approved", "unsure")])
def test_an_error_of_the_apps_own_ends_one_job_only(tmp_path, monkeypatch, claimed, after):
    def broken(app, ctx):
        raise RuntimeError("a bug")
    monkeypatch.setattr(runner, "run", broken)
    app = queued(status=claimed)
    assert worker.run_once(ctx(tmp_path, FakeDriver([]))) is True
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == (after, "a bug")


def test_one_jobs_trouble_never_holds_up_the_rest(tmp_path):
    jobs = [in_batch(name) for name in ("fails first", "needs a code", "fine")]
    driver = FakeDriver([FakeSession(KNOWN, fail_on="fill"), FakeSession(KNOWN, challenges=["code"]),
                         FakeSession(KNOWN), FakeSession(KNOWN)])
    while worker.run_once(ctx(tmp_path, driver)):
        pass
    first, code, fine = (store.get_application(i) for i in jobs)
    assert [a["status"] for a in (first, code, fine)] == ["submitted", "needs_you", "submitted"]
    assert fine["submitted_at"] < first["submitted_at"]
```

  `in_batch(title)` makes a job and a queued batch application (turn 1, no version) and returns its id; `batch_app` uses the same helper before claiming, so put it beside that one. In `tests/test_serve.py` the `calls` fixture also records `"queue"` for `serve.worker.kick`, and the expected orders become `["fetch", "queue", "serve"]` and `["bind", "open", "fetch", "queue", "serve", "close"]`.

- [ ] **Step 2: Run them.** Expected: FAIL (the loop returns at the busy browser).
- [ ] **Step 3: Implement.** `repair_stale` moves inside the loop. After `BrowserBusy` or an error (logged), wait with `_paused.wait(BUSY_WAIT)`, so the recorder can still have the browser at once, and go on. `run_once` turns any other exception into `failed`, or `unsure` with `runner.NO_CONFIRMATION` when the application's status is `submitting`; if that can't be written either, the error goes on to the loop. Update the module's docstring.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Run the whole suite, commit** `The send queue goes on by itself after errors, a busy browser and a restart`.

---

### Task 6: Starting a batch

**Files:**
- Create: `backend/api/batches.py`; Modify: `backend/api/__init__.py` (the import list)
- Test: `tests/test_batch_api.py` (new)

**Interfaces:**
- Consumes: `store.next_batch`, `create_application(..., batch, turn)`, `sites.is_careful`; `_link` from `backend.api.jobs`; `ALREADY_SENT`, `IN_PROGRESS` from `backend.api.applications`; `data.load_pool()`.
- Produces: `POST /api/batches {postings: [posting id, …]}` → 201 `{"batch": int | null, "added": int, "left_out": [{"title", "company", "reason"}]}`; `batches.NOT_THERE = "It is no longer in the feed."`

- [ ] **Step 1: Write the failing tests**, with `client` from `tests.test_api` and postings put in the pool by `data.add_jobs([boards.manual_job(...)])`

```python
def posting(title, url, **kw):
    job = boards.manual_job(title, "Acme", url, "Haifa", "We use Python.")
    for name, value in kw.items():
        setattr(job, name, value)
    data.add_jobs([job])
    return job.id


def start(client, *ids):
    r = client.post("/api/batches", json={"postings": list(ids)})
    assert r.status_code == 201, r.json
    return r.json


def test_ticked_postings_join_the_queue_in_order(client):
    b, a = posting("B", "https://b.example/1", apply_url="https://b.example/form"), posting("A", "https://a.example/1")
    assert start(client, b, a) == {"batch": 1, "added": 2, "left_out": []}
    apps = store.list_applications()[::-1]
    assert [(x["job_title"], x["status"], x["mode"], x["batch"], x["turn"], x["version_id"]) for x in apps] == [
        ("B", "queued", "auto", 1, IN_BATCH, None), ("A", "queued", "auto", 1, IN_BATCH, None)]
    job = store.get_job(apps[0]["job_id"])
    assert (job["company"], job["location"], job["posting"], job["apply_url"], job["links"][0]["url"]) == (
        "Acme", "Haifa", "We use Python.", "https://b.example/form", "https://b.example/1")


def test_linkedin_postings_go_last(client):
    start(client, posting("L", "https://www.linkedin.com/jobs/view/4100000001"))
    assert store.list_applications()[0]["turn"] == LAST


def test_a_job_you_track_is_used_again_under_any_of_its_links(client):
    jid = _job(client, url="https://other.example/7")["job"]["id"]
    ticked = posting("Dev", "https://a.example/1", also_at=[{"source": "lever", "url": "https://other.example/7", "id": "x"}])
    assert start(client, ticked)["added"] == 1
    assert [a["job_id"] for a in store.list_applications()] == [jid] and len(store.list_jobs()) == 1


def test_what_cannot_be_sent_is_left_out_and_named(client):
    one, two = posting("One", "https://a.example/1"), posting("Two", "https://a.example/2")
    start(client, one, two)
    store.update_application(store.list_applications()[-1]["id"], status="submitted")
    assert start(client, one, two, "manual:gone") == {"batch": None, "added": 0, "left_out": [
        {"title": "One", "company": "Acme", "reason": ALREADY_SENT},
        {"title": "Two", "company": "Acme", "reason": IN_PROGRESS},
        {"title": "", "company": "", "reason": NOT_THERE}]}


def test_the_mode_is_the_one_in_settings(client):
    client.put("/api/apply/settings", json={"mode": "review"})
    start(client, posting("A", "https://a.example/1"))
    assert store.list_applications()[0]["mode"] == "review"


@pytest.mark.parametrize("bad", [{}, {"postings": []}, {"postings": "x"}, {"postings": [1]}])
def test_a_batch_needs_postings(client, bad):
    assert client.post("/api/batches", json=bad).status_code == 400
```

  Also: a job marked as sent by hand on its page (`sent_at`, with no application) is left out with `ALREADY_SENT`; a second `start` while the first batch is queued gets the same number; without a profile the answer is 409 with the message `job_resume` gives, and nothing is created.

- [ ] **Step 2: Run them.** Expected: FAIL with 404.
- [ ] **Step 3: Implement.** For each id, in order: look the posting up; find its job by `posting.url` or any `also_at` address (`store.job_for_link`), else create one with the fields `useTailor` sends (`description` as `posting`); a link the app refuses is left out with that error's message. The turn is `LAST` when the recipe of `job.apply_url or posting.apply_url or posting.url` is careful. `ApplicationActive` gives the reason. Kick the worker once at the end.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Run the whole suite, commit** `Ticked postings can be sent as a batch (API)`.

---

### Task 7: What the window shows, worked out without a page

**Files:**
- Create: `frontend/src/components/StageTrack.tsx`, `frontend/src/lib/batch.ts`
- Modify: `frontend/src/api/types.ts`, `frontend/src/api/hooks.ts`, `frontend/src/lib/format.ts`
- Test: `frontend/src/lib/batch.test.tsx` (new)

**Interfaces:**
- Produces:
  - types: `ApplicationSummary` gains `batch: number | null` and `turn: number`; `interface Doing { id: number; step: string; seconds: number }`; `ApplicationList.doing: Doing | null`; `interface BatchStarted { batch: number | null; added: number; left_out: { title: string; company: string; reason: string }[] }`
  - `format.ts`: `duration(seconds: number): string`: `12 s`, from 60 on `1 min` (rounded down); `clockTime(iso: string): string`: `14:02`
  - `StageTrack.tsx`: `type StageState = 'todo' | 'now' | 'done' | 'needs' | 'failed'`; `StageTrack({ stages }: { stages: { label: string; state: StageState }[] })`: symbols joined by a line, each read out as `Form: needs you` (words: `not yet`, `under way`, `done`, `needs you`, `failed`). It knows nothing about applications.
  - `batch.ts`: `STAGES = ['Resume', 'Form', 'Send']`; `interface BatchRow { id: number; title: string; company: string; stages: StageState[]; text: string; time: string; tone: Tone; atEnd: boolean }` (`time`: how long the step under way has taken, apart from the text so that it is never cut off); `interface BatchView { number: number; rows: BatchRow[]; sent: number; needsYou: number; running: boolean; queued: boolean }` (`queued`: a job still waits for its turn, so Stop has something to cancel); `batchView(list: ApplicationList): BatchView | null` (the newest batch; null when there is none)

How a row reads. "Resume" is done once there is a `version_id`.

| Application | Stages (Resume, Form, Send) | Text, tone | Place |
|---|---|---|---|
| submitted | done, done, done | `Sent 14:02`, ok | 1, by `submitted_at` |
| preparing, no version | now, todo, todo | the step and its time, muted | 2 |
| preparing | done, now, todo | same; `needs` instead of the step when it says something (a fix under way) | 2 |
| submitting | done, done, now during the step `submit`, else done, now, todo | same, `needs` too (a run with a fix is `submitting` from its first fill on) | 2 |
| approved, turn < 3 | done, done, todo | `Approved: next`, muted | 3, by turn, then id |
| queued, turn < 3 | by version, todo, todo | `needs` or `Queued`, muted | 4, by turn, then id |
| queued or approved, turn 3 | done, failed, todo; failed, todo, todo without a version | `Failed: one more try later`, bad | end 1, by id |
| review, needs_you | done, needs, todo | `needs` or `Needs you`, warn | end 2, by id |
| unsure | done, done, needs | `Check if it was sent`, warn | end 2, by id |
| failed | done, failed, todo; failed, todo, todo without a version | `Stuck: ` and the error, bad | end 3, by id |
| cancelled | by version, todo, todo | `Cancelled`, muted | end 4, by id |

A step's words: `resume` Building the resume, `start Chrome` Opening the browser, `load page` Opening the form, `read questions` Reading the form, `resume file` Making the PDF, `fill` Filling the form, `next page` Going to the next page, `submit` Sending, `captcha` Solving a captcha, `sign in` Signing in, `picture` Taking a picture of the page, `waiting for you` Waiting for you in the browser, `Claude's diagnosis` Finding out why it failed, and any that starts with `AI ` Answering new questions. The time follows after ` · `. Between steps the text is the status label. From 300 seconds on, except `waiting for you`, the text is `No progress for 5 min` in warn, with the minutes it has really been.

`sent` counts submitted; `needsYou` counts review, needs_you, unsure and failed; `running` is true while any is queued, preparing, approved or submitting.

- [ ] **Step 1: Write the failing tests**: a table-driven test with one case per row of the table above and expected `[stages, text, tone, atEnd]`; and

```ts
it('puts the rows in the order of the queue', () => {
  const list = [
    app({ id: 1, status: 'failed', turn: 3 }), app({ id: 2, status: 'review' }), app({ id: 3, status: 'queued', turn: 3 }),
    app({ id: 4, status: 'queued', turn: 2 }), app({ id: 5, status: 'queued', turn: 1 }), app({ id: 6, status: 'approved' }),
    app({ id: 7, status: 'preparing' }), app({ id: 8, status: 'submitted', submitted_at: '2026-12-28T12:05:00Z' }),
    app({ id: 9, status: 'submitted', submitted_at: '2026-12-28T12:01:00Z' }), app({ id: 10, status: 'cancelled' }),
  ]
  const view = batchView({ applications: list, needs_you: 0, doing: null })!
  expect(view.rows.map((r) => r.id)).toEqual([9, 8, 7, 6, 5, 4, 3, 2, 1, 10])
  expect(view.rows.filter((r) => r.atEnd).map((r) => r.id)).toEqual([3, 2, 1, 10])
  expect([view.sent, view.needsYou, view.running, view.queued]).toEqual([2, 2, true, true])
})
it('shows the newest batch only', …)            // batches 1 and 2 and one sent by hand: number 2, its rows only; none → null
it('says when a step makes no progress', …)     // 299 s "Filling the form · 4 min"; 300 s "No progress for 5 min", warn
it('reads the stages out in words', …)          // renders StageTrack: "Resume: done", "Form: needs you", "Send: not yet"
```

- [ ] **Step 2: Run** `npm --prefix frontend test -- --run src/lib/batch.test.tsx`. Expected: FAIL, no such module.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run it again, and** `npm --prefix frontend run typecheck` and `run lint`. Expected: PASS, clean. Existing tests that build an `ApplicationList` gain the new fields.
- [ ] **Step 5: Run the whole suite, commit** `Work out a batch's rows and stages from the applications list`.

---

### Task 8: The window

**Files:**
- Create: `frontend/src/lib/batchWindow.ts`, `frontend/src/features/apply/BatchRows.tsx`, `frontend/src/features/apply/BatchWindow.tsx`
- Modify: `frontend/src/app/AppShell.tsx`, `frontend/src/main.tsx` (toasts move to `bottom-center`, where the window doesn't cover them)
- Test: `frontend/src/features/apply/BatchWindow.test.tsx` (new)

**Interfaces:**
- Consumes: `batchView`, `BatchRow`, `StageTrack` (Task 7); `useApplications`, `ConfirmDialog`, `Drawer`, `Pill` tones, `usePhone`.
- Produces: `lib/batchWindow.ts`: `openBatchWindow(): void`, `minimizeBatchWindow(): void`, `closeBatchWindow(batch: number): void`, `useBatchWindow(): { small: boolean; closed: number | null }`, kept in `localStorage` under `rb.batch.window` (at first: small, nothing closed) with listeners, as `lib/theme.ts` does. `BatchWindow()` takes no props and shows nothing without a batch.

What it does:
- **PC:** a `region` named `Batch`, fixed bottom right, about 560 px wide and at most 60% of the screen high, scrolling inside, never modal. Header: `Batch · 6 jobs`, `2 sent · 2 at the end`, Stop, Minimize, and Close in place of Stop once nothing runs. Minimized: one button, `Batch: 3 of 8 done · 2 need you`, which opens it.
- **Phone:** that one line sits right above the navigation bar, below an action bar if the page has one, slides away with the bars, and opens a `Drawer` with the same rows and Stop. `AppShell` leaves room for it below the content while it shows.
- A closed batch stays hidden unless it runs again. A row is a link to `/applications?open=<id>` with the full text as its `title`; `End of the queue` heads the first row that is at the end.
- **Stop:** `ConfirmDialog`, title `Stop the batch?`, text `The jobs still queued are cancelled. The one running is left to finish.`, confirm `Stop`, destructive. It posts `/batches/<number>/stop`, which in one transaction cancels the batch's applications that are `queued` or `approved` (each with the event `Cancelled.`) and gives those `preparing` or `submitting` the turn AGAIN, so that a failure doesn't queue them again. `_one_more_try` reads the turn anew for that. An error shows as a toast; the applications and jobs reload.

- [ ] **Step 1: Write the failing tests** with `renderAt` and `stubApi` from `@/test-phone`, and `matchMedia` stubbed to not match for the PC: the open window lists each job's title, company, stages and text; Minimize gives the one line and it opens again; no Close while running, and after Close nothing shows until the batch runs again; `openBatchWindow()` shows a closed one; Stop asks, then posts to the batch's `stop` once; on the server, Stop leaves started, waiting and ended jobs and other batches alone, and a job that was running fails without a second try; a row links to its application; on a phone the line opens a dialog named `Batch · 3 jobs`; with no batch nothing renders.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them, typecheck, lint.** Expected: PASS, clean.
- [ ] **Step 5: Run the whole suite, commit** `A window shows where each job of a batch is`.

---

### Task 9: Ticks in the feed

**Files:**
- Create: `frontend/src/features/feed/useTicks.ts`, `frontend/src/features/feed/BatchBar.tsx`
- Modify: `frontend/src/features/feed/FeedCard.tsx`, `frontend/src/pages/FeedPage.tsx`
- Test: `frontend/src/pages/FeedPage.test.tsx`

**Interfaces:**
- Consumes: `POST /batches` and `BatchStarted`; `openBatchWindow`; `PhoneActionBar`, `ConfirmDialog`, `useApplySettings`.
- Produces: `useTicks(): { ids: string[]; has(id: string): boolean; toggle(id: string): void; clear(): void }` (in the order ticked, kept while the page is open); `BatchBar({ ids, onClear }: { ids: string[]; onClear: () => void })`; `FeedCard` gains `ticked: boolean` and `onTick: () => void`.

Exact copy:
- Checkbox label: `Tick <title>`. Bar: `6 ticked`, `Clear`, `Send 6`.
- Dialog title: `Send 6 applications?` (`Send 1 application?`), confirm `Send 6`.
- Automatic: `The app builds a resume for each posting and sends it without showing it to you first. A job that needs you waits at the end of the queue. Keep this computer on until the batch is done.`
- Review: `Your setting is Review, so every application stops for you before it is sent. Keep this computer on until the batch is done.`
- Left out: a warning toast, `2 left out`, with `<title>, <company>: <reason>` for each; for one that has left the feed, only the reason.

- [ ] **Step 1: Write the failing tests** in `FeedPage.test.tsx`: ticks on page 1 are still there after going to page 2 and changing a filter, and the bar counts both; `Send 2` asks, then posts `{ postings: ['j3', 'j1'] }` in the order ticked, clears the ticks and opens the window (`rb.batch.window` is no longer small); Review mode shows the Review text; a `left_out` answer shows the toast (mock `sonner`), and with `added: 0` the window stays as it was; after sending, the applications and jobs are asked for again; **removing a ticked posting unticks it**; on a phone, tapping the checkbox doesn't open the description.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** On the PC the bar sticks to the top of the list; on a phone it is a `PhoneActionBar`, and the page gets its `max-md:pb-14`. The checkbox's touch area on a phone is at least 40 px and lies above the title's tap area.
- [ ] **Step 4: Run them, typecheck, lint.** Expected: PASS, clean.
- [ ] **Step 5: Run the whole suite, commit** `Job feed: tick postings and send them as a batch`.

---

### Task 10: README, and a look at the whole thing

**Files:**
- Modify: `README.md` (the **Applications** and **Job feed** entries of "The app"; leave the **Job search setup** entry alone, it has uncommitted changes elsewhere)

- [ ] **Step 1: Describe it in the README:** ticking and sending; what a job does when it needs you or fails; the second try and "stuck"; the order of the queue; the window and Stop; hung steps; that the queue goes on when the app starts and the computer has to stay on; that LinkedIn jobs need an unlocked desktop.
- [ ] **Step 2: See it run, with made-up data.** Create the database `resume_builder_test_batch_demo`, bring it up with `DATABASE_URL=… .venv/bin/alembic upgrade head` (this also proves the migration on an empty database), and fill it with a throwaway script in the scratch folder: the tests' profile, 25 made-up postings, and a batch with one application for each row of Task 7's table. Build the frontend and serve with `APPLY_WORKER=0 DATABASE_URL=… .venv/bin/flask --app backend run --port 8010` (not `python -m backend`, which would fetch the feed).
- [ ] **Step 3: Check in a browser**, at 1440 × 900 and 390 × 844, light and dark: ticking across pages, the bar, the question, the window open and minimized over the feed, a job page and Applications, long and Hebrew titles, the phone line and its drawer. Fix what looks wrong and take a screenshot of each.
- [ ] **Step 4: Run the whole suite, typecheck and lint one last time.** Expected: all pass.
- [ ] **Step 5: Commit** `README: sending postings as a batch`. Drop the `resume_builder_test_batch_*` databases made for this work. After merging, the shared test database needs its tables made anew once (`docker exec resume-builder-db psql -U resume -d resume_builder_test -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"`), and the next `make serve` migrates the real one: tell the user both, and ask before the first.
