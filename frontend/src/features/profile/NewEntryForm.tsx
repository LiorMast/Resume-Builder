import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { YearsField } from '@/features/profile/YearsField'
import type { Obj } from '@/lib/profile'
import { addEntry, SECTIONS } from '@/lib/profileSections'

interface Props {
  section: string
  profile: Obj
  onAdd: (profile: Obj, id: string) => void
  onCancel: () => void
}

const listed = (words: string[]) => (words.length > 1 ? `${words.slice(0, -1).join(', ')} and ${words.at(-1)}` : words[0])

/** A short form for a new job, project, degree…: what its headline needs, its years and its facts. The rest can wait. */
export function NewEntryForm({ section, profile, onAdd, onCancel }: Props) {
  const spec = SECTIONS[section]
  const asked = spec.fields.filter((f) => f.required || f.quick || f.key === 'date')
  const hasYears = spec.fields.some((f) => f.key === 'startDate')
  const [values, setValues] = useState<Record<string, string>>({})
  const [facts, setFacts] = useState('')
  const missing = spec.fields.filter((f) => f.required && !values[f.key]?.trim())

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (missing.length) return
    const trimmed = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v.trim()]))
    const { profile: next, id } = addEntry(profile, section, trimmed, facts.split('\n').map((text) => ({ text, status: 'verified' })))
    onAdd(next, id)
  }

  return (
    <form onSubmit={submit} className="max-w-2xl space-y-5">
      <header>
        <h2 className="text-lg font-semibold tracking-tight">New {spec.singular}</h2>
        <p className="text-muted-foreground">Fill in what the resume shows. Everything else can be added once it's in.</p>
      </header>
      <div className="grid gap-3 sm:grid-cols-2">
        {asked.map((f, i) => (
          <label key={f.key} className={f.kind === 'long' ? 'space-y-1 sm:col-span-2' : 'space-y-1'}>
            <span className="text-muted-foreground block text-xs">{f.label}{f.required && <span className="text-bad"> *</span>}</span>
            {f.kind === 'long'
              ? <Textarea value={values[f.key] ?? ''} rows={3} dir="auto" className="bg-card" onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
              : <Input value={values[f.key] ?? ''} dir="auto" autoFocus={i === 0} required={f.required} className="bg-card h-8"
                  inputMode={f.kind === 'year' ? 'numeric' : undefined} onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />}
          </label>
        ))}
      </div>
      {hasYears && <YearsField from={values.startDate ?? ''} to={values.endDate ?? ''} onChange={(startDate, endDate) => setValues({ ...values, startDate, endDate })} />}
      <label className="block space-y-1">
        <span className="text-muted-foreground block text-xs">Facts, one per line (they're added as verified)</span>
        <Textarea value={facts} rows={4} dir="auto" className="bg-card" onChange={(e) => setFacts(e.target.value)}
          placeholder="Built the regression suite in Playwright." />
      </label>
      <div className="flex items-center gap-2">
        <Button type="submit" disabled={missing.length > 0}><Plus />Add {spec.singular}</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
        {missing.length > 0 && <span className="text-muted-foreground text-xs">Needs {listed(missing.map((f) => f.label.toLowerCase()))}</span>}
      </div>
    </form>
  )
}
