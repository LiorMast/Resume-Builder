import { ChevronRight, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { JsonEditor } from '@/components/JsonEditor'
import { SearchInput } from '@/components/FilterBar'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { FactList } from '@/features/profile/FactList'
import { blankLike, COLUMN_CHOICES, entryTitle, isLong, isObj, isTable, type Json, type Obj } from '@/lib/profile'
import { fieldLabel, type FieldKind } from '@/lib/profileSections'
import { cn } from '@/lib/utils'

interface FieldProps {
  label: string
  /** Missing (undefined) is drawn as an empty field of `kind`. */
  value: Json | undefined
  onChange: (v: Json) => void
  /** The id of the entry this value sits in (new facts get ids under it). */
  entityId?: string
  /** The key this value is under: `facts` lists get the facts editor. */
  name?: string
  /** What to draw when there is no value yet, and `long` for text that gets a text box. */
  kind?: FieldKind
  /** A table's columns, for when it has no rows. */
  columns?: string[]
  /** The profile section, for the labels of nested fields. */
  section?: string
}

/** The value a missing field starts from. */
const EMPTY: Partial<Record<FieldKind, Json>> = { list: [], table: [], bool: false }

const rowsFor = (s: string) => Math.min(12, Math.max(2, s.split('\n').length + Math.floor(s.length / 100)))

function Labeled({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="block"><span className="text-muted-foreground mb-1 block text-xs">{label}</span>{children}</label>
}

/** Any profile value as a form: picks a text field, switch, list, table, entry cards or a facts editor by shape. */
export function ProfileField({ label, value: given, onChange, entityId, name, kind, columns, section }: FieldProps) {
  const value: Json = given === undefined ? (kind && EMPTY[kind] !== undefined ? EMPTY[kind]! : kind === 'number' ? null : '') : given
  if (typeof value === 'boolean') return <label className="flex items-center gap-2 text-[13px]"><Switch checked={value} onCheckedChange={onChange} />{label}</label>
  if (typeof value === 'number' || (kind === 'number' && value === null)) {
    return <Labeled label={label}><Input type="number" step="any" value={value ?? ''} className="bg-card h-8"
      onChange={(e) => onChange(e.target.value === '' ? null : Number(e.target.value))} /></Labeled>
  }
  if (typeof value === 'string' || value === null) {
    const s = value ?? ''
    return (
      <Labeled label={label}>
        {isLong(s) || kind === 'long' ? <Textarea value={s} rows={rowsFor(s)} dir="auto" className="bg-card" onChange={(e) => onChange(e.target.value)} />
          : <Input value={s} dir="auto" className="bg-card h-8" onChange={(e) => onChange(value === null && !e.target.value ? null : e.target.value)} />}
      </Labeled>
    )
  }
  if (Array.isArray(value)) {
    if (name === 'facts' && value.every(isObj)) {
      return <Labeled label={label}><FactList facts={value as Obj[]} onChange={onChange} entityId={entityId ?? ''} /></Labeled>
    }
    if (kind === 'table' || isTable(value)) return <TableEditor label={label} rows={value as Obj[]} onChange={onChange} columns={columns} section={section} />
    if (value.every((x) => typeof x === 'string' && !x.includes('\n'))) {
      const text = (value as string[]).join('\n')
      return <Labeled label={`${label} (one per line)`}><Textarea value={text} rows={rowsFor(text)} dir="auto" className="bg-card"
        onChange={(e) => onChange(e.target.value.split('\n').map((x) => x.trim()).filter(Boolean))} /></Labeled>
    }
    if (value.every(isObj)) return <EntryList label={label} entries={value as Obj[]} onChange={onChange} section={section} />
    return <Labeled label={`${label} (as JSON: its items have different shapes)`}><JsonEditor label={label} value={value} rows={8} onChange={(v, ok) => ok && onChange(v as Json)} /></Labeled>
  }
  return <Labeled label={label}><ObjectFields value={value} onChange={onChange} entityId={entityId} section={section} /></Labeled>
}

/** An object: short values side by side, longer and nested ones below, each labelled in plain words. */
export function ObjectFields({ value, onChange, entityId, section }: { value: Obj; onChange: (v: Obj) => void; entityId?: string; section?: string }) {
  const keys = Object.keys(value)
  const short = keys.filter((k) => { const v = value[k]; return v === null || (typeof v !== 'object' && !isLong(v)) })
  const rest = keys.filter((k) => !short.includes(k))
  const id = typeof value.id === 'string' ? value.id : entityId
  const set = (k: string) => (v: Json) => onChange({ ...value, [k]: v })
  return (
    <div className="space-y-4">
      {short.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {short.map((k) => <ProfileField key={k} label={fieldLabel(section, k)} name={k} value={value[k]} onChange={set(k)} entityId={id} section={section} />)}
        </div>
      )}
      {rest.map((k) => isObj(value[k]) ? (
        <fieldset key={k} className="rounded-md border p-3">
          <legend className="px-1 text-[13px] font-medium">{fieldLabel(section, k)}</legend>
          <ObjectFields value={value[k] as Obj} onChange={set(k)} entityId={id} section={section} />
        </fieldset>
      ) : <ProfileField key={k} label={fieldLabel(section, k)} name={k} value={value[k]} onChange={set(k)} entityId={id} section={section} />)}
    </div>
  )
}

/** A list of flat records as a grid: dropdowns for statuses and tiers, "a; b" for lists. `columns` are used while it has no rows. */
export function TableEditor({ label, rows, onChange, columns = [], section }: { label: string; rows: Obj[]; onChange: (v: Json) => void; columns?: string[]; section?: string }) {
  const [q, setQ] = useState('')
  const cols = rows.length ? [...new Set(rows.flatMap((r) => Object.keys(r)))] : columns
  const listCols = new Set(cols.filter((c) => rows.some((r) => Array.isArray(r[c]))))
  const numCols = new Set(cols.filter((c) => rows.some((r) => typeof r[c] === 'number')))
  const set = (i: number, c: string, raw: string) => {
    const v: Json = listCols.has(c) ? raw.split(';').map((x) => x.trim()).filter(Boolean) : numCols.has(c) ? (raw === '' ? 0 : Number(raw)) : raw
    onChange(rows.map((r, j) => (j === i ? { ...r, [c]: v } : r)))
  }
  const needle = q.trim().toLowerCase()
  const shown = rows.map((r, i) => [r, i] as const).filter(([r]) => !needle || JSON.stringify(r).toLowerCase().includes(needle))
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-muted-foreground text-xs">{label}: {rows.length} {rows.length === 1 ? 'row' : 'rows'}{listCols.size > 0 && '. Separate list items with ;'}</p>
        {rows.length > 15 && <SearchInput value={q} onChange={setQ} placeholder={`Find in ${label}`} className="w-56 max-md:w-44" />}
      </div>
      <div className="bg-card max-h-[560px] overflow-auto rounded-md border max-md:max-h-none">
        <table className="w-full text-[13px] max-md:block">
          <thead className="bg-muted sticky top-0 z-10 max-md:hidden"><tr>{cols.map((c) => <th key={c} className="px-2 py-1.5 text-left text-xs font-medium">{fieldLabel(section, c)}</th>)}<th className="w-8" /></tr></thead>
          <tbody className="max-md:block">
            {shown.map(([r, i]) => (
              // On a phone a row is a block: two cells beside each other, each under its header.
              <tr key={i} className="border-t max-md:relative max-md:grid max-md:grid-cols-2 max-md:gap-x-2 max-md:py-2 max-md:pr-10 max-md:pl-2 max-md:first:border-t-0">
                {cols.map((c) => {
                  const v = r[c]
                  const shownValue = Array.isArray(v) ? v.join('; ') : v === null || v === undefined ? '' : String(v)
                  const choices = COLUMN_CHOICES[c]
                  return (
                    <td key={c} className="p-0.5">
                      <span className="text-muted-foreground px-1.5 text-xs md:hidden" aria-hidden>{fieldLabel(section, c)}</span>
                      {choices ? (
                        <select value={shownValue} onChange={(e) => set(i, c, e.target.value)} className="h-7 w-full rounded bg-transparent px-1 hover:bg-accent">
                          {[...new Set([...choices, shownValue])].map((o) => <option key={o} value={o}>{o}</option>)}
                        </select>
                      ) : (
                        <input value={shownValue} dir="auto" onChange={(e) => set(i, c, e.target.value)} aria-label={fieldLabel(section, c)}
                          className={cn('h-7 w-full min-w-24 rounded bg-transparent px-1.5 outline-none hover:bg-accent focus:bg-background focus:ring-2 focus:ring-ring/40 max-md:h-9 max-md:border max-md:text-base', numCols.has(c) && 'text-right md:w-16 md:min-w-16')} />
                      )}
                    </td>
                  )
                })}
                <td className="max-md:absolute max-md:top-2 max-md:right-1"><Button variant="ghost" size="icon-xs" aria-label="Delete row" onClick={() => onChange(rows.filter((_, j) => j !== i))}><Trash2 /></Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Button variant="outline" size="sm" className="bg-card" onClick={() => onChange([...rows, (rows[0] ? blankLike(rows[0]) : Object.fromEntries(cols.map((c) => [c, '']))) as Obj])}><Plus />Add a row</Button>
    </div>
  )
}

/** Entries (jobs, projects…) as cards that open, each with Remove; "Add" copies the first entry's shape. */
function EntryList({ label, entries, onChange, section }: { label: string; entries: Obj[]; onChange: (v: Json) => void; section?: string }) {
  const [opened, setOpened] = useState<Set<number>>(new Set())
  return (
    <div className="space-y-2">
      {entries.map((e, i) => (
        <Collapsible key={i} open={opened.has(i)} onOpenChange={(o) => setOpened((s) => { const n = new Set(s); if (o) n.add(i); else n.delete(i); return n })}
          className="bg-card rounded-lg border">
          <CollapsibleTrigger className="hover:bg-accent/50 flex w-full items-center gap-2 rounded-lg px-3 py-2.5 text-left">
            <ChevronRight className={cn('size-4 transition-transform', opened.has(i) && 'rotate-90')} />
            <span className="flex-1 font-medium" dir="auto">{entryTitle(e, `${label} ${i + 1}`)}</span>
            {Array.isArray(e.facts) && <span className="text-muted-foreground text-xs">{e.facts.length} facts</span>}
          </CollapsibleTrigger>
          <CollapsibleContent className="space-y-4 border-t p-3">
            <ObjectFields value={e} onChange={(v) => onChange(entries.map((x, j) => (j === i ? v : x)))} section={section} />
            <Button variant="ghost" size="sm" className="text-bad" onClick={() => onChange(entries.filter((_, j) => j !== i))}><Trash2 />Remove this entry</Button>
          </CollapsibleContent>
        </Collapsible>
      ))}
      <Button variant="outline" size="sm" className="bg-card" onClick={() => { onChange([...entries, (entries[0] ? blankLike(entries[0]) : {}) as Obj]); setOpened((s) => new Set(s).add(entries.length)) }}>
        <Plus />Add {entries.length ? 'an entry' : `to ${label}`}
      </Button>
    </div>
  )
}
