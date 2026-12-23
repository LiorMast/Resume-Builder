# Add from profile — design

2026-12-22. Put facts and whole entries of the profile on a job's resume by hand.

## Asked for

- A popover on the job page to add text from the profile manually.
- Single facts, and whole entries the generator left out (a project past the Projects limit).
- It opens from both places: "+ Add a bullet" under an entry (that entry's facts) and "Add from profile" in the header
  (the whole profile).

## Approaches

- **Reuse the job's hand changes** (picked): a fact is one more `added` bullet, a whole entry is an `added` record with
  only its `{entity}`. No new column, and it works on generated resumes and on ones started from a saved version.
- **Raise the job's `max_projects`**: no new code, but it can't name a project and does nothing on a saved version.

## Design

- `tools/generate.py` builds every job, project and service with one helper, `_entry`. `add_entries` uses it to put
  an entry on a finished resume: projects last, jobs and services in the profile's order, no sentence repeated.
- `profile_entries` lists what can be picked, and what the resume already has: the fact itself (disabled in the list) or a
  library sentence that says it (a hint; it can still be added). Unconfirmed facts are listed with their tag.
- Adding a fact of an entry that is not on the resume brings the entry too.
- Adding an entry that was removed puts it back.
- Removing a hand-added bullet keeps it in `added` and lists it in `removed`, so Undo brings it back.
- `ProfilePopover` is the only new component; both places use it. The one under an entry links to the Library tab.

## Limits

- Education and certificate facts are not listed: those entries hold no bullets on the resume.
- An added fact keeps the words it had when it was added, like an added library sentence.
