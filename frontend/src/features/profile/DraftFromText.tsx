import { useMutation } from '@tanstack/react-query'
import { Loader2, Plus, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import { toastError } from '@/api/hooks'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { InlineEdit } from '@/components/InlineEdit'
import { Segmented } from '@/components/Segmented'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Textarea } from '@/components/ui/textarea'
import { FactStatus } from '@/features/profile/FactList'
import { ProviderSelect } from '@/features/workspace/ProviderSelect'
import { isObj, type Json, type Obj } from '@/lib/profile'
import { applyDraft, entryHeadline, SECTIONS, sectionOf } from '@/lib/profileSections'

interface Reply {
  facts: { entity: string; text: string }[]
  entries: { section: string; fields: Obj; facts: string[] }[]
  skills: { name: string; category: string }[]
}
interface Fact { on: boolean; text: string; status: string }
interface Picks {
  facts: (Fact & { entity: string })[]
  entries: { on: boolean; section: string; fields: Obj; facts: Fact[] }[]
  skills: { on: boolean; name: string; category: string; tier: string }[]
}

// Pasted resumes are where embellishments came from, so suggested facts start unconfirmed and skills as listed.
const fact = (text: string): Fact => ({ on: true, text, status: 'unconfirmed' })
const toPicks = (r: Reply): Picks => ({
  facts: r.facts.map((f) => ({ ...fact(f.text), entity: f.entity })),
  entries: r.entries.map((e) => ({ on: true, section: e.section, fields: e.fields, facts: e.facts.map(fact) })),
  skills: r.skills.map((s) => ({ on: true, ...s, tier: 'listed' })),
})
const countPicked = (p: Picks) => p.facts.filter((f) => f.on).length + p.skills.filter((s) => s.on).length
  + p.entries.filter((e) => e.on).reduce((n, e) => n + 1 + e.facts.filter((f) => f.on).length, 0)

interface Props {
  profile: Obj
  /** The profile with the picked suggestions, the list item to show, and how many were added. */
  onApply: (profile: Obj, firstId: string, count: number) => void
}

/** Paste a resume, a LinkedIn section or notes; the AI suggests facts, entries and skills; you pick which to add. */
export function DraftFromText({ profile, onApply }: Props) {
  const [text, setText] = useState('')
  const [provider, setProvider] = useState('')
  const [picks, setPicks] = useState<Picks | null>(null)
  const draft = useMutation({
    mutationFn: () => api<Reply>('/profile/draft', { json: { text, provider } }),
    onSuccess: (r) => setPicks(toPicks(r)),
    onError: toastError,
  })

  if (!picks) {
    return (
      <form className="max-w-2xl space-y-4" onSubmit={(e) => { e.preventDefault(); if (text.trim()) draft.mutate() }}>
        <header>
          <h2 className="text-lg font-semibold tracking-tight">Add from text</h2>
          <p className="text-muted-foreground">Paste a resume, a LinkedIn section, a transcript or your own notes. The AI suggests facts, entries and
            skills that aren't in your profile yet, and you choose which to add.</p>
        </header>
        <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={12} dir="auto" className="bg-card" aria-label="Text to add from"
          placeholder="QA Engineer, Acme (2024 – now): built the Playwright regression suite…" />
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={!text.trim() || draft.isPending}>
            {draft.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}{draft.isPending ? 'Reading the text…' : 'Suggest additions'}
          </Button>
          <ProviderSelect value={provider} onChange={setProvider} />
        </div>
        <p className="text-muted-foreground text-xs">The text is sent to the AI provider without your name, email, phone and profile links. Nothing is
          added until you choose it.</p>
      </form>
    )
  }

  const picked = countPicked(picks)
  const total = picks.facts.length + picks.entries.length + picks.skills.length
  const setFact = (i: number, patch: Partial<Fact>) => setPicks({ ...picks, facts: picks.facts.map((f, j) => (j === i ? { ...f, ...patch } : f)) })
  const setEntry = (i: number, patch: Partial<Picks['entries'][number]>) => setPicks({ ...picks, entries: picks.entries.map((e, j) => (j === i ? { ...e, ...patch } : e)) })
  const setSkill = (i: number, patch: Partial<Picks['skills'][number]>) => setPicks({ ...picks, skills: picks.skills.map((s, j) => (j === i ? { ...s, ...patch } : s)) })
  const verifyAll = () => setPicks({
    ...picks,
    facts: picks.facts.map((f) => ({ ...f, status: 'verified' })),
    entries: picks.entries.map((e) => ({ ...e, facts: e.facts.map((f) => ({ ...f, status: 'verified' })) })),
  })
  const categories = [...new Set([...inventory(profile).map((s) => String(s.category ?? '')), ...picks.skills.map((s) => s.category)])].filter(Boolean)
  const apply = () => {
    const keep = <T extends { on: boolean }>(xs: T[]) => xs.filter((x) => x.on)
    const { profile: next, firstId } = applyDraft(profile, {
      facts: keep(picks.facts),
      entries: keep(picks.entries).map((e) => ({ ...e, facts: keep(e.facts) })),
      skills: keep(picks.skills),
    })
    onApply(next, firstId, picked)
  }
  const byEntity = [...new Set(picks.facts.map((f) => f.entity))]

  return (
    <div className="max-w-3xl space-y-6">
      <header className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-lg font-semibold tracking-tight">Suggested additions</h2>
          <p className="text-muted-foreground">
            {total ? 'Untick what you don\'t want and edit the wording. Facts start unconfirmed: mark the ones you know are true.'
              : 'Nothing new in this text: what it mentions is already in your profile, or was rejected before.'}
          </p>
        </div>
        <Button variant="ghost" size="sm" onClick={() => setPicks(null)}>Use other text</Button>
      </header>

      {byEntity.length > 0 && (
        <Group title="New facts for entries you have">
          {byEntity.map((entity) => (
            <div key={entity} className="space-y-1">
              <h4 className="text-[13px] font-medium" dir="auto">{headlineOf(profile, entity)}</h4>
              <ul className="divide-y">
                {picks.facts.map((f, i) => f.entity === entity && <FactPick key={i} fact={f} onChange={(p) => setFact(i, p)} />)}
              </ul>
            </div>
          ))}
        </Group>
      )}

      {picks.entries.length > 0 && (
        <Group title="New entries">
          {picks.entries.map((e, i) => {
            const { title, subtitle } = entryHeadline(e.section, e.fields)
            return (
              <div key={i} className="bg-card space-y-1 rounded-lg border p-3">
                <label className="flex items-start gap-2.5">
                  <Checkbox className="mt-1" checked={e.on} onCheckedChange={(on) => setEntry(i, { on: on === true })} />
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium" dir="auto">{title}</span>
                    <span className="text-muted-foreground block text-[13px]" dir="auto">New {SECTIONS[e.section].singular}{subtitle && ` · ${subtitle}`}</span>
                  </span>
                </label>
                {e.on && e.facts.length > 0 && (
                  <ul className="divide-y pl-6">
                    {e.facts.map((f, j) => <FactPick key={j} fact={f} onChange={(p) => setEntry(i, { facts: e.facts.map((x, k) => (k === j ? { ...x, ...p } : x)) })} />)}
                  </ul>
                )}
              </div>
            )
          })}
        </Group>
      )}

      {picks.skills.length > 0 && (
        <Group title="New skills">
          <ul className="divide-y">
            {picks.skills.map((s, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2.5 py-1.5">
                <Checkbox checked={s.on} onCheckedChange={(on) => setSkill(i, { on: on === true })} aria-label={`Add ${s.name}`} />
                <InlineEdit value={s.name} required placeholder="Skill" onSave={(name) => setSkill(i, { name })} className="min-w-24 flex-1 font-medium" />
                <ChoiceSelect label="Category" value={s.category} options={Object.fromEntries(categories.map((c) => [c, c]))}
                  onChange={(category) => setSkill(i, { category })} className="w-44" />
                <Segmented label="Tier" value={s.tier} options={['evidenced', 'listed']} onChange={(tier) => setSkill(i, { tier })}
                  tone={(t) => (t === 'evidenced' ? 'bg-ok/15 text-ok' : 'bg-warn/15 text-warn')} />
              </li>
            ))}
          </ul>
        </Group>
      )}

      {total > 0 && (
        <div className="bg-card/95 bars-hidden:bottom-0 sticky bottom-0 flex max-md:bottom-(--phone-nav) flex-wrap items-center gap-2 border-t py-3 backdrop-blur">
          <Button disabled={!picked} onClick={apply}><Plus />Add {picked} selected</Button>
          <Button variant="outline" className="bg-card" onClick={verifyAll}>Mark all facts verified</Button>
        </div>
      )}
    </div>
  )
}

const inventory = (p: Obj) => (Array.isArray(p.skillInventory) ? (p.skillInventory as Json[]).filter(isObj) : [])

function headlineOf(profile: Obj, id: string): string {
  const section = sectionOf(profile, id)
  const entry = section && (profile[section] as Json[]).filter(isObj).find((e) => e.id === id)
  if (!section || !entry) return id
  const { title, subtitle } = entryHeadline(section, entry)
  return subtitle ? `${title}, ${subtitle}` : title
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="space-y-2"><h3 className="font-medium">{title}</h3>{children}</section>
}

function FactPick({ fact, onChange }: { fact: Fact; onChange: (patch: Partial<Fact>) => void }) {
  return (
    <li className="flex items-start gap-2.5 py-1.5">
      <Checkbox className="mt-1.5" checked={fact.on} onCheckedChange={(on) => onChange({ on: on === true })} aria-label="Add this fact" />
      <FactStatus status={fact.status} onChange={(status) => onChange({ status })} />
      <InlineEdit multiline required value={fact.text} placeholder="A fact" onSave={(text) => onChange({ text })}
        className={fact.on ? 'flex-1 py-0.5' : 'text-muted-foreground flex-1 py-0.5 line-through'} />
    </li>
  )
}
