# Resume title from the posting, with a title dictionary

Date: 2026-12-27. Status: approved.

## Why

Every resume was headed "Software Engineer": the title came from library titles marked `verified`, and nearly none were,
so it fell back to the profile's Headline. A resume should carry the title of the job it is for, and the kind of job
should help choose its sentences.

## Goals

- Head each resume with the posting's own title, cleaned up; a configurable default when none can be worked out.
- Group similar titles in a dictionary the user can edit, like the keyword dictionary, each group with its keywords.
- Suggest a group's other titles, to pick from on the resume.

Not goals: claiming a level (every level word is dropped), changing saved versions, changing the coverage score.

## Approaches

| Approach | Trade-off |
|---|---|
| Rules only | Instant and private; unclear titles get the default |
| **Rules, then AI if stuck (chosen)** | Handles unclear titles; those postings are sent to the AI provider |
| AI for every job | Every posting is sent, slower, needs a run over existing jobs |

For the wording, the posting's own title was chosen over always using the group's name, with the group's titles suggested.

## The title dictionary

`components/titles.json` is the starting copy; an edited one is the `titles` document, changed in Settings and applied at
once (no rebuild). `{group: {aliases, keywords}}`: the group's name and aliases are the titles that count as it (case
ignored, hyphens and spaces alike, Hebrew with or without the gender ending), and the longest one found decides. The
keywords are names from the keyword dictionary; the starting ones are what the feed's postings for those titles ask for.

## The title on a resume

The first of:

1. `jobs.headline`: the title picked on the job page, or the AI's answer
2. the posting's title without brackets, Hebrew, job numbers, years, level words and what follows the role
3. the name of the group the posting's title belongs to
4. the profile's Headline (Profile → basics), the default

When only 4 is left, the job page asks the AI once (`POST /jobs/<id>/title`), sending the job's title and posting and
nothing about the user. Its answer is stored in `jobs.headline`; if it finds none, the default is stored. A failed call
stores nothing and is tried when the job is opened again. Changing the job's title clears `jobs.headline`.

A resume started from a saved version also gets this job's title.

## Choosing sentences

The posting's keywords rank first, as before. The group's keywords break ties between bullets, and between summaries,
that match the posting equally well. They are never "wanted", so they don't count in coverage or gaps.

## Suggestions

The posting's title, the group's name and its English aliases that name a role. A title naming a skill that neither the
posting nor the group asks for is left out. The feed's "Add role" suggestions use the same dictionary.
