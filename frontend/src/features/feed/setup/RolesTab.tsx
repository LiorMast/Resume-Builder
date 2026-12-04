import { Loader2, Plus, Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import { toastError } from '@/api/hooks'
import type { FeedProfile } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { fromLines, toLines } from '@/lib/feed'
import { useSaveProfile } from './useSaveProfile'

interface Draft { name: string; titles: string; active: boolean }

const toDraft = (p: FeedProfile): Draft[] => p.roles.map((r) => ({ ...r, titles: toLines(r.titles) }))
const toRoles = (d: Draft[]) => d.filter((r) => r.name.trim()).map((r) => ({ ...r, name: r.name.trim(), titles: fromLines(r.titles) }))

/** The roles you want: a job enters the feed only if its title matches a title of an active role. */
export function RolesTab({ profile }: { profile: FeedProfile }) {
  const [draft, setDraft] = useState(() => toDraft(profile))
  const [name, setName] = useState('')
  const [adding, setAdding] = useState(false)
  const save = useSaveProfile('Roles saved')
  const dirty = JSON.stringify(toRoles(draft)) !== JSON.stringify(profile.roles)
  const edit = (i: number, patch: Partial<Draft>) => setDraft(draft.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  async function addRole() {
    setAdding(true)
    try {
      const titles = await api<string[]>(`/feed/suggest-titles?role=${encodeURIComponent(name.trim())}`)
      setDraft([...draft, { name: name.trim(), titles: toLines(titles), active: true }])
      setName('')
    } catch (e) {
      toastError(e as Error)
    } finally {
      setAdding(false)
    }
  }

  return (
    <div className="max-w-3xl space-y-4">
      <p className="text-muted-foreground text-[13px]">
        A job enters the feed only if its title matches a title of an active role, in English or Hebrew (<bdi>“מפתח/ת”</bdi> also
        matches <bdi>“מפתח”</bdi>, and “Full Stack” also matches “Full-Stack” and “Fullstack”). With no active role, every title passes.
      </p>
      {draft.map((r, i) => (
        <div key={i} className="bg-card space-y-2 rounded-lg border p-3">
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-[13px]"><Switch checked={r.active} onCheckedChange={(active) => edit(i, { active })} />Active</label>
            <Input value={r.name} onChange={(e) => edit(i, { name: e.target.value })} aria-label="Role" className="h-8 flex-1 font-medium" dir="auto" />
            <Button size="icon-sm" variant="ghost" aria-label={`Delete ${r.name}`} onClick={() => setDraft(draft.filter((_, j) => j !== i))}><Trash2 /></Button>
          </div>
          <label className="block space-y-1">
            <span className="text-muted-foreground text-xs">Titles that count as this role, one per line or separated by commas</span>
            <Textarea rows={5} value={r.titles} onChange={(e) => edit(i, { titles: e.target.value })} dir="auto" />
          </label>
        </div>
      ))}
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) addRole() }}>
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Add a role, e.g. Junior QA Automation Engineer"
          aria-label="Add a role" className="bg-card" dir="auto" />
        <Button type="submit" variant="outline" className="bg-card" disabled={!name.trim() || adding}>
          {adding ? <Loader2 className="animate-spin" /> : <Plus />}Add role
        </Button>
      </form>
      <p className="text-muted-foreground text-xs">Common roles (QA automation, full stack, backend, frontend, DevOps, software engineer, support, data) start with a list of English and Hebrew titles you can edit.</p>
      <Button disabled={!dirty || save.isPending} onClick={() => save.mutate({ ...profile, roles: toRoles(draft) })}>
        {save.isPending ? <Loader2 className="animate-spin" /> : <Save />}Save roles
      </Button>
    </div>
  )
}
