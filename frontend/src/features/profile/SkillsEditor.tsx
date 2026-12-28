import { FolderPlus, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { SearchInput } from '@/components/FilterBar'
import { PillPanel } from '@/components/PillPanel'
import { Segmented } from '@/components/Segmented'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { isObj, type Json, type Obj, SKILL_TIERS, syncSkills, TIER_MEANING } from '@/lib/profile'
import { cn } from '@/lib/utils'

interface Props {
  profile: Obj
  problems: string[]
  onChange: (profile: Obj) => void
}

/** How a pill of each tier looks. */
const TIER_TONE: Record<string, string> = {
  evidenced: '',
  listed: 'text-warn ring-warn/40',
  rare: 'text-muted-foreground ring-0 border border-dashed',
  rejected: 'text-bad ring-bad/30 [&>button]:line-through',
}
const TIER_SELECTED: Record<string, string> = { evidenced: 'bg-ok/15 text-ok', listed: 'bg-warn/15 text-warn', rare: '', rejected: 'bg-bad/15 text-bad' }

const objs = (v: Json | undefined) => (Array.isArray(v) ? v.filter(isObj) : [])
const str = (v: Json | undefined) => (typeof v === 'string' ? v : '')
const same = (a: string, b: string) => a.localeCompare(b, undefined, { sensitivity: 'accent' }) === 0

/** Skills by category and soft skills, each skill a pill. Writes skillInventory (and `skills`, kept in step) and softSkills. */
export function SkillsEditor({ profile, problems, onChange }: Props) {
  const inventory = objs(profile.skillInventory)
  const soft = objs(profile.softSkills)
  const [q, setQ] = useState('')
  const [addTo, setAddTo] = useState('')
  // Categories added here that have no skill yet.
  const [added, setAdded] = useState<string[]>([])
  const categories = [...new Set([...objs(profile.skills).map((c) => str(c.name)), ...inventory.map((s) => str(s.category)), ...added])]

  const setInventory = (next: Obj[], skills: Json = profile.skills) => onChange({ ...profile, skillInventory: next, skills: syncSkills(next, skills) })
  const setSoft = (next: Obj[]) => onChange({ ...profile, softSkills: next })
  const patchSkill = (i: number, patch: Obj) => setInventory(inventory.map((s, j) => (j === i ? { ...s, ...patch } : s)))
  const hasProblem = (name: string) => problems.some((p) => p.includes(`'${name}'`))
  const needle = q.trim().toLocaleLowerCase()
  const matches = (name: string) => !needle || name.toLocaleLowerCase().includes(needle)

  const addSkill = (category: string) => (name: string) => {
    const taken = inventory.find((s) => same(str(s.name), name))
    if (taken) return `${str(taken.name)} is already in ${str(taken.category)}`
    setInventory([...inventory, { name, category, tier: 'evidenced', evidence: [], resumeCount: 0 }])
  }
  const renameCategory = (from: string) => (to: string) => {
    if (categories.some((c) => c !== from && same(c, to))) return void toast.error(`There is already a category named ${to}`)
    setAdded(added.map((c) => (c === from ? to : c)))
    setInventory(inventory.map((s) => (s.category === from ? { ...s, category: to } : s)),
      objs(profile.skills).map((c) => (c.name === from ? { ...c, name: to } : c)))  // keeps its place in `skills`
  }
  const deleteCategory = (category: string) => {
    setAdded(added.filter((c) => c !== category))
    setInventory(inventory.filter((s) => s.category !== category))
  }
  const addCategory = () => {
    let name = 'New category', n = 2
    while (categories.includes(name)) name = `New category ${n++}`
    setAdded([...added, name])
  }

  const panels = categories.map((category) => {
    const all = inventory.map((s, i) => [s, i] as const).filter(([s]) => s.category === category)
    return { category, all, shown: all.filter(([s]) => matches(str(s.name))) }
  }).filter((p) => !needle || p.shown.length)
  const softShown = soft.map((s, i) => [s, i] as const).filter(([s]) => matches(str(s.name)))
  const typed = q.trim()
  const canAdd = !!typed && !inventory.some((s) => same(str(s.name), typed)) && !soft.some((s) => same(str(s.name), typed))
  const target = categories.includes(addTo) ? addTo : categories[0] ?? 'Other'
  const addTyped = () => { if (!addSkill(target)(typed)) setQ('') }

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <p className="text-muted-foreground text-[13px] max-md:hidden">Click a skill to edit it, × removes it, and the field at the end of a category adds one.</p>
        <ul className="max-md:side-scroll grid max-w-3xl gap-x-6 gap-y-1.5 text-xs sm:grid-cols-2" aria-label="Tiers">
          {SKILL_TIERS.map((t) => (
            <li key={t} className="flex items-center gap-1.5">
              <span className={cn('ring-border w-20 shrink-0 rounded-full px-2 py-0.5 text-center ring-1 ring-inset', TIER_TONE[t])}>{t}</span>
              <span className="text-muted-foreground">{TIER_MEANING[t]}</span>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-center gap-2">
          <SearchInput value={q} onChange={setQ} placeholder="Find or add a skill" className="w-64 max-md:w-auto max-md:min-w-36 max-md:flex-1" />
          {canAdd && (
            <form className="flex items-center gap-2 text-[13px] max-md:order-last max-md:w-full max-md:flex-wrap" onSubmit={(e) => { e.preventDefault(); addTyped() }}>
              <span>Add <b dir="auto">{typed}</b> to</span>
              <ChoiceSelect label="Category" value={target} options={Object.fromEntries(categories.map((c) => [c, c]))} onChange={setAddTo} className="w-44" />
              <Button type="submit" size="sm"><Plus />Add skill</Button>
            </form>
          )}
          <Button variant="outline" size="sm" className="bg-card ml-auto" onClick={addCategory}><FolderPlus />Add category</Button>
        </div>
      </div>

      <div className="space-y-3">
        {panels.map(({ category, all, shown }) => (
          <PillPanel key={category} title={category} total={all.length} addPlaceholder="Add skill…"
            items={shown.map(([s, i]) => ({
              key: String(i), label: str(s.name), title: `${s.tier}${Array.isArray(s.evidence) && s.evidence.length ? ` · ${s.evidence.join(', ')}` : ''}`,
              className: cn(TIER_TONE[str(s.tier)], hasProblem(str(s.name)) && 'ring-bad ring-2'),
            }))}
            onAdd={addSkill(category)}
            onRemove={(key) => setInventory(inventory.filter((_, j) => j !== Number(key)))}
            onRename={renameCategory(category)}
            actions={
              <ConfirmDialog destructive title={`Delete ${category}?`} confirm="Delete category"
                description={all.length ? `Its ${all.length} skill${all.length > 1 ? 's are' : ' is'} removed from your profile too.` : 'The category has no skills.'}
                onConfirm={() => deleteCategory(category)}
                trigger={<Button variant="ghost" size="icon-xs" aria-label={`Delete ${category}`}><Trash2 /></Button>} />
            }
            renderEditor={(key, close) => {
              const i = Number(key), s = inventory[i]
              return (
                <>
                  <NameField value={str(s.name)} taken={inventory.filter((_, j) => j !== i).map((x) => str(x.name))} onSave={(name) => patchSkill(i, { name })} />
                  <ChoiceSelect label="Category" showLabel value={str(s.category)} options={Object.fromEntries(categories.map((c) => [c, c]))}
                    onChange={(c) => { close(); patchSkill(i, { category: c }) }} />
                  <div className="space-y-1">
                    <span className="text-muted-foreground text-xs">Tier</span>
                    <Segmented label="Tier" value={str(s.tier)} options={SKILL_TIERS} tone={(t) => TIER_SELECTED[t]} onChange={(tier) => patchSkill(i, { tier })} />
                    <p className="text-muted-foreground text-xs">{TIER_MEANING[str(s.tier)]}</p>
                  </div>
                  <LinesField label="Evidence (one per line: a fact id, course or document)" value={Array.isArray(s.evidence) ? s.evidence.map(String) : []}
                    onSave={(evidence) => patchSkill(i, { evidence })} />
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground text-xs">On {Number(s.resumeCount ?? 0)} of your source resumes</span>
                    <Button variant="ghost" size="sm" className="text-bad" onClick={() => { close(); setInventory(inventory.filter((_, j) => j !== i)) }}><Trash2 />Delete</Button>
                  </div>
                </>
              )
            }} />
        ))}
      </div>

      {(!needle || softShown.length > 0) && <PillPanel title="Soft skills" total={soft.length} addPlaceholder="Add soft skill…"
        items={softShown.map(([s, i]) => ({ key: String(i), label: str(s.name), title: str(s.evidence) }))}
        onAdd={(name) => {
          const taken = soft.find((s) => same(str(s.name), name))
          if (taken) return `${str(taken.name)} is already a soft skill`
          setSoft([...soft, { name, evidence: '' }])
        }}
        onRemove={(key) => setSoft(soft.filter((_, j) => j !== Number(key)))}
        renderEditor={(key, close) => {
          const i = Number(key), s = soft[i]
          const patch = (p: Obj) => setSoft(soft.map((x, j) => (j === i ? { ...x, ...p } : x)))
          return (
            <>
              <NameField value={str(s.name)} taken={soft.filter((_, j) => j !== i).map((x) => str(x.name))} onSave={(name) => patch({ name })} />
              <TextField label="Evidence" value={str(s.evidence)} onSave={(evidence) => patch({ evidence })} />
              <div className="flex justify-end">
                <Button variant="ghost" size="sm" className="text-bad" onClick={() => { close(); setSoft(soft.filter((_, j) => j !== i)) }}><Trash2 />Delete</Button>
              </div>
            </>
          )
        }} />}
    </div>
  )
}

/** A name saved as you type while it is valid; an empty name or one in `taken` shows why and is not saved. */
function NameField({ value, taken, onSave }: { value: string; taken: string[]; onSave: (name: string) => void }) {
  const [draft, setDraft] = useState(value)
  const name = draft.trim()
  const error = !name ? 'A name is needed' : taken.some((t) => same(t, name)) ? `${name} already exists` : ''
  return (
    <label className="block space-y-1">
      <span className="text-muted-foreground text-xs">Name</span>
      <Input value={draft} dir="auto" className="h-8" aria-invalid={!!error}
        onChange={(e) => {
          setDraft(e.target.value)
          const next = e.target.value.trim()
          if (next && next !== value && !taken.some((t) => same(t, next))) onSave(next)
        }}
        onBlur={() => error && setDraft(value)} />
      {error && <span className="text-bad block text-xs">{error}</span>}
    </label>
  )
}

/** Text saved as you type; the field keeps what you typed, so it isn't reformatted under you. */
function TextField({ label, value, onSave }: { label: string; value: string; onSave: (text: string) => void }) {
  const [draft, setDraft] = useState(value)
  return (
    <label className="block space-y-1">
      <span className="text-muted-foreground text-xs">{label}</span>
      <Textarea value={draft} rows={3} dir="auto" onChange={(e) => { setDraft(e.target.value); onSave(e.target.value) }} />
    </label>
  )
}

function LinesField({ label, value, onSave }: { label: string; value: string[]; onSave: (lines: string[]) => void }) {
  return <TextField label={label} value={value.join('\n')} onSave={(t) => onSave(t.split('\n').map((x) => x.trim()).filter(Boolean))} />
}
