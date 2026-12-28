# Batch apply: tick postings in the feed, walk away — design

Date: 2026-12-28. Status: approved. Builds on
[2026-12-10-auto-apply-design.md](2026-12-10-auto-apply-design.md) and
[2026-12-23-apply-diagnosis-design.md](2026-12-23-apply-diagnosis-design.md).

## Why

Applying takes a visit to each posting: Tailor resume, then Send application. The goal is to **tick several postings in
the job feed, press Send, and walk away**. The app builds each resume and sends it. A window shows where every job is
and which ones are stuck.

## Decided with you

- A batch runs on its own from start to end. Nothing in it waits for you while other jobs could go on.
- A job that needs you, for any reason, moves to the end of the queue.
- A job that fails gets its fixes first, and only then moves to the end of the queue.
- It runs through the send queue the app already has (approach 1 below).

## Goals, non-goals, anti-goals

- **Goals:**
  - One press sends every ticked posting that can be sent without you.
  - One job's trouble never holds up the rest.
  - The window says, for each job: its stage, for how long, and what is wrong.
- **Non-goals:**
  - Choosing postings for you.
  - Several applications at once.
  - Loosening the rules on when an application stops for you.
  - Keeping the computer awake.
- **Anti-goals (a failure even if it works):**
  - A job is applied to twice.
  - An answer you never approved is sent.
  - The window shows a job as moving when it isn't.

## Approaches considered

1. **The existing send queue (chosen).** Each ticked posting joins it at once, and building the resume becomes its first
   step. Reviews, fixes and retries already work there, and each job's status is kept in one place. One job at a time.
2. **A batch runner on top of the queue.** Could build every resume first and pause a whole batch, but two places would
   track each job and could disagree.
3. **Several browsers at once.** Faster, but the sign-ins live in one Chrome profile that only one Chrome can use, and
   sites are likelier to suspect a bot. Speed matters little once you have walked away.

A loop in the web page was ruled out: it stops when the tab closes.

## Starting a batch

- Every feed card gets a checkbox. Ticks survive paging, filtering and sorting, and go when you leave the page.
- While anything is ticked, a bar shows **6 ticked · Clear · Send 6**. On the PC it sticks to the top of the list; on a
  phone it is the action bar above the navigation.
- **Send 6** asks once, since sent applications can't be taken back. It says that resumes go out without you seeing them
  first, that some jobs will wait for you at the end, and that the computer has to stay on. With Review mode set in
  Settings it says that every job will stop for you instead.
- For each posting the server finds the job you already track by its link, or makes one as Tailor resume does. It then
  queues an application in the mode set in Settings.
- A posting whose job was already sent, or has an application in progress, is left out, and a message names it.
- A batch started while another still has jobs queued or running joins it. Otherwise it is a new one.

## The order of the queue

| Turn | Which | Why |
|---|---|---|
| 0 | Sent by hand from a job page | You are waiting for that one |
| 1 | The batch, in the order you ticked them | |
| 2 | The batch's LinkedIn postings | The app may wait 10 minutes for you at a check there |
| 3 | Failed jobs, for their second try | |

As now, a job you are at (**I'm here**) goes before all of these, then one you approved. Within a turn, oldest first. A
second try goes last even when you had approved the job; it keeps the answers you approved.

## What happens to each job

```
queued → resume → form → send → sent
                   │       └→ may have been sent ───────────→ end: check it yourself (never tried again)
                   ├→ needs you ────────────────────────────→ end: waits for you
                   └→ fails → fixes (as set in Settings) ───→ end: one more try → sent, or stuck
```

- **Resume:** built when the job's turn comes, so changes you make to a job before then count. An unclear title is asked
  of the AI, as on the job page; without an answer the profile's Headline is used. The resume is saved as a version.
- **Needs you:** a new question, a site with no approved submission, a sign-in, an unsolved captcha, a code, or a form
  that still shows an error after Submit once its fixes are used up. The app sets the job aside and starts the next
  one. When you deal with it, it goes first in the queue.
- **Fails:** the self-repair runs right away, with the tries set in Settings (now 5). Then the job goes to the end for
  **one more try**, because some failures pass, such as Chrome not starting. That try gets fixes only if none were tried
  before. If it fails too, the job is **stuck**, and Retry is up to you.
- **No second try** where it can't help or could harm: the job is closed, it has no link, it is on LinkedIn, or it may
  already have been sent.

## The window

```
┌ Batch · 6 jobs ───────────────── 2 sent · 2 at the end ── Stop · – ┐
│                      Resume   Form    Send                         │
│ Backend Dev · A        ●───────●───────●    Sent 14:02             │
│ QA Engineer · B        ●───────●───────●    Sent 14:03             │
│ Integrator · C         ●───────◐            Fixing, 2 of 5 · 1 min │
│ Data Analyst · D       ○                    Queued                 │
│ ─ end of the queue ─                                               │
│ Support Eng · F        ●───────✕            Failed, one more try   │
│ DevOps · E             ●───────!            2 new answers to check │
└────────────────────────────────────────────────────────────────────┘
```

- **Where:** docked at the bottom right, over every page. It never blocks the page behind it. Minimized, it is one line:
  "Batch: 3 of 8 done · 2 need you". On a phone that line sits above the navigation and opens a drawer. It opens when a
  batch starts and can be closed once nothing in the batch is queued or running.
- **Rows** follow the queue: finished, working, queued, then the end of the queue (second tries, those that need you,
  stuck ones). Each state has a word and a symbol, not only a colour.
- **The working row** shows the step under way and its time, such as "Filling the form · 12 s".
- **Pressing a row** opens that application on the Applications page, where you review, retry or mark it as sent.
- **Stop** asks first, then cancels every job still queued, second tries included. The one running is left to finish.

## When something hangs

- A step that has run for 5 minutes turns amber: "No progress for 5 min".
- At 10 minutes the app closes its own Chrome, which frees the step (tested with a page that never answers). The job
  goes to the end without fixes, since a hang isn't a mistake in the steps. If Submit was already pressed, it becomes
  **Check if sent** instead.
- Steps with their own time limit are left alone: waiting for you (10 minutes) and Claude's or the AI's replies. Only a
  page that stops answering while it waits for you is ended too, 10 minutes after your time is up.

## Gaps in the queue that walking away exposes

| Today | Change |
|---|---|
| After a restart, the queue goes on only when a page is opened | It goes on when the app starts |
| With the browser in use by another copy of the app, the queue stops | It looks again every minute |
| A job cut off by a restart is picked up only when the worker starts anew 2 minutes later | Looked for all the time; the worker stays up for 3 idle minutes instead of 1 |

With the desktop locked, the browser runs hidden, as it does now. LinkedIn needs a window you can see, so its jobs fail
then with that message.

## How it is built

- **Database:** two columns on `applications`: `batch` (a number, null when sent by hand) and `turn` (0 to 3, as above).
  One migration. No new status: "stuck" is `failed` in a batch, and a second try is `queued` with turn 3.
- **Starting:** `POST /api/batches` with the postings' ids answers `{batch, added, left_out: [{title, company, reason}]}`.
  Making a job from a posting and saving a resume as a version move out of the route handlers into shared functions.
- **The runner:** a batch application with no version yet builds one as its first step (`resume`), and notes the job's
  coverage. An approved application whose version was deleted still fails, as now. Whether a failure earns the second
  try is decided where a failed run is written down (`settle`).
- **Retry** and **I'm here** set the turn to 0: you are there, so it runs like a job sent by hand.
- **The step under way** is kept in memory by `timing.step`, which every step already goes through. `GET
  /api/applications` gains `doing: {id, step, seconds}`. The worker's heartbeat thread reads it to end a hung step.
- **The window** needs no other call: it reads the applications list the app already asks for every 3 seconds. One
  function in `frontend/src/lib` turns that list into ordered rows with stages, and is tested without a page.
- **Stop** is one call, `POST /api/batches/<number>/stop`: one database update cancels what is still waiting for its
  turn, so a job that starts at that moment is left to finish. If that one fails, it gets no second try: the batch is over.
- The README describes batches, the window and the new order of the queue.

## Tests

- Ticked postings become jobs and applications; tracked ones are reused; sent and in-progress ones are left out.
- The queue's order, with every turn, an approved job and an attended one.
- A failed job: fixes, then the end, then one more try without new fixes, then stuck. No second try for one that may have
  been sent, is closed, has no link, or is on LinkedIn.
- A job that needs you doesn't hold up the next one.
- A hung step is ended, before Submit (end of the queue) and after it (Check if sent), and the next job runs.
- A job cut off by a restart, and a browser in use by another copy.
- The rows and stages for every status; ticks across pages; the bar and window on the PC and on a phone.

## My calls, to check while reading

1. One question before a batch starts, and none after that.
2. A failed job's second try, without a second round of fixes.
3. Jobs you send by hand go ahead of the batch.
4. A job you already track goes out with your edits. If it has linked short versions, all of them are used, because only
   the job page can measure how many it takes to fit.
5. A hung step is ended after 10 minutes.

## Left out, easy to add later

- Tick all.
- A message when the batch is done (the Applications badge already counts what needs you).
- Approving one application on a new site and having the site's other waiting ones follow.
