import { ChevronRight, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { FactList } from '@/features/profile/FactList'
import { ProfileField } from '@/features/profile/ProfileField'
import { YearsField } from '@/features/profile/YearsField'
import { isObj, type Json, type Obj } from '@/lib/profile'
import { entryHeadline, factsOf, fieldLabel, type FieldSpec, SECTIONS, unconfirmedCount } from '@/lib/profileSections'
import { cn } from '@/lib/utils'

interface Props {
  section: string
  entry: Obj
  problems: string[]
  /** `undo` names a removal, so it can be undone. */
  onChange: (entry: Obj, undo?: string) => void
  onDelete: () => void
}

/** Fields laid out side by side when short, full width when they hold a list, a table or a paragraph. */
const wide = (f: FieldSpec) => f.kind === 'long' || f.kind === 'list' || f.kind === 'table'

/** One job, service, degree, certificate or project: its facts first, then its details, then what is rarely needed. */
export function EntryDetail({ section, entry, problems, onChange, onDelete }: Props) {
  const spec = SECTIONS[section]
  const id = String(entry.id)
  const { title, subtitle } = entryHeadline(section, entry)
  const set = (k: string) => (v: Json) => onChange({ ...entry, [k]: v })
  const facts = factsOf(entry)
  const toCheck = unconfirmedCount(entry)
  const hasYears = spec.fields.some((f) => f.key === 'startDate')
  const shown = spec.fields.filter((f) => !f.more && f.key !== 'startDate' && f.key !== 'endDate')
  const more = spec.fields.filter((f) => f.more)
  const known = new Set(['id', 'facts', 'he', ...spec.fields.map((f) => f.key)])
  const other = Object.keys(entry).filter((k) => !known.has(k))
  const he = isObj(entry.he as Json) ? entry.he as Obj : null

  const field = (f: FieldSpec) => (
    <div key={f.key} className={cn(wide(f) && 'sm:col-span-2')}>
      <ProfileField label={f.label} name={f.key} kind={f.kind} columns={f.columns} section={section} entityId={id} value={entry[f.key]} onChange={set(f.key)} />
    </div>
  )

  return (
    <article className="space-y-6">
      <header className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-lg font-semibold tracking-tight" dir="auto">{title}</h2>
          {subtitle && <p className="text-muted-foreground" dir="auto">{subtitle}</p>}
        </div>
        <ConfirmDialog destructive title={`Delete ${title}?`} confirm={`Delete ${spec.singular}`} onConfirm={onDelete}
          description={`It is removed from your profile${facts.length ? ` with its ${facts.length} ${facts.length === 1 ? 'fact' : 'facts'}` : ''}. You can undo this right after.`}
          trigger={<Button variant="ghost" size="sm" className="text-muted-foreground hover:text-bad"><Trash2 /><span className="max-md:sr-only">Delete</span></Button>} />
      </header>

      {problems.length > 0 && (
        <ul className="border-bad/40 bg-bad/5 text-bad list-disc space-y-0.5 rounded-md border py-2 pr-3 pl-7 text-[13px]" aria-label="Problems to fix">
          {problems.map((p) => <li key={p}>{p}</li>)}
        </ul>
      )}

      <section className="space-y-2" aria-labelledby={`${id}-facts`}>
        <div className="flex flex-wrap items-baseline gap-x-3">
          <h3 id={`${id}-facts`} className="font-medium">Facts</h3>
          <span className="text-muted-foreground text-xs">
            {facts.length} {facts.length === 1 ? 'fact' : 'facts'}{toCheck > 0 && <span className="text-warn">, {toCheck} to check</span>}.
            Only verified facts go on resumes as written.
          </span>
        </div>
        <FactList entityId={id} facts={facts} onChange={(next, undo) => onChange({ ...entry, facts: next }, undo)} />
      </section>

      <section className="space-y-3" aria-labelledby={`${id}-details`}>
        <h3 id={`${id}-details`} className="font-medium">Details</h3>
        {hasYears && <YearsField from={String(entry.startDate ?? '')} to={String(entry.endDate ?? '')}
          onChange={(startDate, endDate) => onChange({ ...entry, startDate, endDate })} />}
        <div className="grid gap-3 sm:grid-cols-2">{shown.map(field)}</div>
      </section>

      {(more.length > 0 || he || other.length > 0) && (
        <MoreDetails>
          <div className="grid gap-3 sm:grid-cols-2">{more.map(field)}</div>
          {he && (
            <fieldset className="space-y-3 rounded-md border p-3" dir="auto">
              <legend className="px-1 text-[13px] font-medium">Hebrew</legend>
              <div className="grid gap-3 sm:grid-cols-2">
                {Object.keys(he).map((k) => (
                  <div key={k} className={cn(Array.isArray(he[k]) && 'sm:col-span-2')}>
                    <ProfileField label={`${fieldLabel(section, k)} (Hebrew)`} value={he[k]} onChange={(v) => set('he')({ ...he, [k]: v })} />
                  </div>
                ))}
              </div>
            </fieldset>
          )}
          {other.map((k) => <ProfileField key={k} label={fieldLabel(section, k)} name={k} section={section} entityId={id} value={entry[k]} onChange={set(k)} />)}
        </MoreDetails>
      )}
    </article>
  )
}

function MoreDetails({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="space-y-3">
      <CollapsibleTrigger className="text-muted-foreground hover:text-foreground flex items-center gap-1.5 font-medium max-md:min-h-11">
        <ChevronRight className={cn('size-4 transition-transform', open && 'rotate-90')} />More details
      </CollapsibleTrigger>
      <CollapsibleContent className="space-y-4">{children}</CollapsibleContent>
    </Collapsible>
  )
}
