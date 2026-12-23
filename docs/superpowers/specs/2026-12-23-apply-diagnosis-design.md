# Auto-apply: failed applications diagnose and repair themselves — design

Approved 2026-12-23. Builds on [2026-12-10-auto-apply-design.md](2026-12-10-auto-apply-design.md).

## Context

A failed application left one error line and one screenshot, and its page was closed. Finding the cause meant
reproducing the failure by hand. Now a failure leaves a full report, `claude -p` works out a fix, the app tries it on
the live site, and this repeats until the application goes through or a limit is reached. The report and every fix stay
in a folder, so the recipe can be fixed for good later.

## Decided

- **Tries:** *n* in total (default 3). The first *n − k* add **repair steps** to the recipe; the last *k* (default 1)
  run the recipe with its **code rewritten**. Both are sliders in Settings. *n* = 0: a report and a diagnosis only.
- **What may have been sent is diagnosed, never sent again.** You choose Mark as sent or Submit again, as before.
- **Claude sees everything, uncovered**, for diagnoses only. Ordinary form questions stay masked as they were.
- **A fix that changes an answer stops for review** once the form is filled. Other fixes go through on their own.

## Goals, non-goals, anti-goals

- **Goals:** a failure explains itself; one that a change of steps or code can solve is solved without you; what was
  learned is kept in a form a permanent fix can be made from.
- **Non-goals:** editing the repository; using one application's fix for other applications; repairing a browser that
  won't start, a sign-in or a captcha.
- **Anti-goals (a failure even if it works):**
  - An application is sent twice.
  - An answer you never approved is sent.
  - Passwords, cookies or request headers end up in a report.

## Approaches considered

1. **Repair steps first, rewritten code last (chosen).** Steps use the format recorded macros already have, are easy to
   check, and can't do much harm; code can solve what steps can't.
2. **Steps only.** Safer, but no help when the recipe's own logic is what's wrong. Setting *k* to 0 gives this.
3. **Code only.** One mechanism, but every small fix would run unreviewed code.

## What happens on a failure

| Failure | Report and diagnosis | Tries a fix |
|---|---|---|
| The page won't open as expected, no form, a field won't fill, Next or Submit not found | yes | yes |
| The form shows an error after Submit | yes | only if Claude too reads the page as **not sent** |
| No confirmation, or a crash after Submit | yes, with Claude's view on whether it was sent | never |
| Chrome won't start | yes | no: a fix to the recipe can't help |
| Captcha, sign-in, cancelled, nobody answered, no link, job deleted | no: nothing to explain | no |

Any visible alert counts as a form error, so an "error" after Submit can be a thank-you. That is why it takes Claude's
"not sent" to try again; when Claude reads it as sent, the application becomes **Check if sent**.

Meanwhile the application stays `preparing`, with a line such as "Trying a fix (2 of 3): …", so Cancel works and the
job takes no second send. One that may have been sent stays `submitting` instead: if the app stops while Claude looks, it
becomes **Check if sent** and is never queued again. The queue waits, since there is one browser.

## When you say it failed

Added 2026-12-23. Only you can know that an application the app took for sent never arrived. **It failed…**, on an
application that is Sent or Check if sent, asks what went wrong (required) and then:

1. The application becomes `failed` with your words. What sending it did is taken back: the job's sent mark, when it is
   this application's version, and its count towards trusting the recipe.
2. Claude diagnoses it from your words and what the last run left: the evidence in its report, or only the newest
   screenshot when it left none (a run that seemed to go well keeps no pages or network log). This needs no browser, so
   it runs beside the queue. If the app stops meanwhile, the application stays failed, without a diagnosis.
3. A fix of the first kind the settings allow is checked and kept in `applications.fix`, shown as **For Retry**.
   **Nothing is sent until you press Retry**; a Retry that fails goes through the loop above. When Claude thinks the
   application was sent after all, it says so and prepares no fix.

## Parts

- `runner.py`: `attempt()` runs an application once and returns a `Failure` or nothing. `run()` hands a failure to
  `Context.recover` and writes the final status of whatever failure is left. A run with a fix never makes a recipe
  trusted.
- `evidence.py`: what a page looked like when it failed: screenshots, each frame's HTML, the values the form held,
  errors, console, what was posted and requests that failed.
- `report.py`: the folder, written as things happen.
- `doctor.py`: what Claude is asked and must reply: the cause, whether it was sent, a reason to give up, the permanent
  fix in words, and the fix to try. Text from the page is marked as data, not instructions.
- `fixes.py`: checks a fix and puts it around the recipe, or in its place. `codecheck.py` reads rewritten code before
  it is loaded.
- `healing.py`: the loop, and the diagnosis of a failure you reported (`reported`).
- `applications.diagnosis` holds what the app shows; `applications.fix` the fix that works, so approving the
  application, or **I'm here**, runs with it too.

## Guards

- **Steps** come from a fixed list of actions. A step types or chooses only the question's own answer, uploads only the
  CV, and goes only to the form's own site. Only the steps for Submit can send the form: one elsewhere that would is
  not taken.
- **Code** may import only what recipes use. No files, processes, cookies, storage or `eval`, and no addresses the
  original didn't have. It is checked again right before it runs. A refused fix counts as a try, and Claude is told why.
- **What the form holds** is compared with your answers after each page when a fix is in use. A value that is none of
  them, and wasn't there before, stops for review.
- **A thank-you before Submit** (a fix sent the form early) makes the application Check if sent.

## The folder

`~/.local/share/resume-builder/diagnoses/` (`APPLY_DIAGNOSES_DIR` moves it), readable only by you:

```
2026-12-23-1532-app38-generic/
  report.md       what failed, the cause, each try and its result, the suggested permanent fix
  report.json     the same, with the job, settings, questions, answers, log, the app's commit and Chrome's version
  recipe.py       the recipe as it ran (macro.json for a recorded macro), and the CV that was uploaded
  try-0/          the failure: error.txt, form.png, window.png, *.html, values.json, network.json, console.log
  try-1/ …        fix.json, or recipe.py and recipe.diff; the same evidence when it failed again
```

## Accepted risks

- **Rewritten code runs unreviewed**, with your user's access, in a browser that holds your sign-ins, and is written
  after reading a page someone else controls. The check blocks the obvious misuse; it is not a sandbox.
- **Not every custom widget can be read.** A changed answer inside one could go unnoticed.
- **Reports hold personal data in plain files**, until you delete them.
