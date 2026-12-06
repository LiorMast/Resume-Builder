import { Loader2, Save } from 'lucide-react'
import { useState } from 'react'
import type { FeedProfile } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Textarea } from '@/components/ui/textarea'
import { YearsRange } from '@/components/YearsRange'
import { fromLines, toLines } from '@/lib/feed'
import { JOB_TYPE_LABELS, LANGUAGE_LABELS, LEVEL_LABELS, WORK_LABELS } from '@/lib/labels'
import { useSaveProfile } from './useSaveProfile'

type ListKey = 'exclude_title' | 'exclude_text' | 'locations'
type ChoiceKey = 'seniority' | 'work_model' | 'employment_type' | 'languages'

const LINES: { key: ListKey; label: string; placeholder: string; help: string }[] = [
  { key: 'exclude_title', label: 'Hide jobs whose title has', placeholder: 'Senior\nTeam Lead\nבכיר', help: 'One word or phrase per line.' },
  { key: 'exclude_text', label: 'Hide jobs whose title or text has', placeholder: 'security clearance\nסיווג ביטחוני', help: 'One word or phrase per line.' },
  { key: 'locations', label: 'Locations', placeholder: 'Tel Aviv\nתל אביב\nPetah Tikva\nRemote', help: 'The job’s location must contain one of these. “Remote” lets remote jobs in.' },
]
const CHOICES: { key: ChoiceKey; label: string; options: Record<string, string> }[] = [
  { key: 'seniority', label: 'Seniority', options: LEVEL_LABELS },
  { key: 'work_model', label: 'Work model', options: WORK_LABELS },
  { key: 'employment_type', label: 'Employment type', options: JOB_TYPE_LABELS },
  { key: 'languages', label: 'Posting language', options: LANGUAGE_LABELS },
]

/** The profile with its word lists as text, one entry per line, as the text areas edit them. */
type Draft = Omit<FeedProfile, ListKey> & Record<ListKey, string>
const toDraft = (p: FeedProfile): Draft =>
  ({ ...p, exclude_title: toLines(p.exclude_title), exclude_text: toLines(p.exclude_text), locations: toLines(p.locations) })
const toProfile = (d: Draft): FeedProfile =>
  ({ ...d, exclude_title: fromLines(d.exclude_title), exclude_text: fromLines(d.exclude_text), locations: fromLines(d.locations) })

/** Standing filters on every job in the feed. Left empty, a filter restricts nothing. */
export function FiltersTab({ profile }: { profile: FeedProfile }) {
  const [draft, setDraft] = useState(() => toDraft(profile))
  const save = useSaveProfile('Filters saved')
  const dirty = JSON.stringify(toProfile(draft)) !== JSON.stringify(profile)
  const toggle = (key: ChoiceKey, value: string, on: boolean) =>
    setDraft({ ...draft, [key]: on ? [...draft[key], value] : draft[key].filter((v) => v !== value) })

  return (
    <div className="max-w-4xl space-y-5">
      <p className="text-muted-foreground text-[13px]">Every filter is optional: left empty, it restricts nothing. A job whose level, work model, employment type or location the posting doesn't state always passes.</p>
      <div className="grid gap-4 md:grid-cols-3">
        {LINES.map((f) => (
          <label key={f.key} className="block space-y-1 text-[13px]">
            <span className="font-medium">{f.label}</span>
            <Textarea rows={5} value={draft[f.key]} placeholder={f.placeholder} dir="auto" onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
            <span className="text-muted-foreground text-xs">{f.help}</span>
          </label>
        ))}
      </div>
      <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-4">
        {CHOICES.map((c) => (
          <fieldset key={c.key} className="space-y-1.5 text-[13px]">
            <legend className="mb-1 font-medium">{c.label}</legend>
            {Object.entries(c.options).map(([v, label]) => (
              <label key={v} className="flex items-center gap-2"><Checkbox checked={draft[c.key].includes(v)} onCheckedChange={(on) => toggle(c.key, v, on === true)} />{label}</label>
            ))}
          </fieldset>
        ))}
      </div>
      <fieldset className="space-y-1.5 text-[13px]">
        <legend className="mb-1 font-medium">Years of experience the job asks for</legend>
        <div className="w-60">
          <YearsRange from={draft.min_years} to={draft.max_years}
            onChange={(lo, hi) => setDraft({ ...draft, min_years: lo || null, max_years: hi || null })} />
        </div>
        <span className="text-muted-foreground text-xs">Empty or 0 sets no bound. A job that doesn't say how many years it asks for always passes.</span>
      </fieldset>
      <Button disabled={!dirty || save.isPending} onClick={() => save.mutate(toProfile(draft))}>
        {save.isPending ? <Loader2 className="animate-spin" /> : <Save />}Save filters
      </Button>
    </div>
  )
}
