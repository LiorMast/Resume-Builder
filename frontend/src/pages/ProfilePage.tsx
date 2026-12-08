import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { History, Loader2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useBlocker } from 'react-router'
import { toast } from 'sonner'
import { api, ApiError } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DetailDrawer } from '@/components/DetailDrawer'
import { JsonEditor } from '@/components/JsonEditor'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ProfileField } from '@/features/profile/ProfileField'
import { SkillsEditor } from '@/features/profile/SkillsEditor'
import { dateTime } from '@/lib/format'
import { isObj, type Json, type Obj, problemSections, sectionTitle } from '@/lib/profile'
import { cn } from '@/lib/utils'

interface Saved { version_id: number | null; data: Obj | null }

/** Sections not in the nav: `skills` and `softSkills` are edited (and `skills` kept in step) on the Skills page. */
const HIDDEN = new Set(['$schema', 'skills', 'softSkills'])
const SKILL_SECTIONS = ['skillInventory', 'skills', 'softSkills']

export function ProfilePage() {
  const qc = useQueryClient()
  const { data: saved } = useQuery({ queryKey: ['profile'], queryFn: () => api<Saved>('/profile') })
  const [draft, setDraft] = useState<Obj | null>(null)
  const [base, setBase] = useState<number | null>(null)
  const [mode, setMode] = useState<'form' | 'json'>('form')
  const [jsonValid, setJsonValid] = useState(true)
  const [section, setSection] = useState('basics')
  const [problems, setProblems] = useState<string[]>([])
  const [showProblems, setShowProblems] = useState(false)
  const [history, setHistory] = useState(false)

  useEffect(() => {
    if (saved?.data && draft === null) { setDraft(saved.data); setBase(saved.version_id) }
  }, [saved, draft])

  const dirty = !!draft && !!saved?.data && JSON.stringify(draft) !== JSON.stringify(saved.data)

  // Check the draft as you edit.
  useEffect(() => {
    if (!draft) return
    const t = setTimeout(() => api<{ problems: string[] }>('/profile/validate', { json: { data: draft } }).then((r) => setProblems(r.problems), () => {}), 400)
    return () => clearTimeout(t)
  }, [draft])

  // Don't lose unsaved changes by leaving the page.
  const blocker = useBlocker(dirty)
  useEffect(() => {
    if (blocker.state === 'blocked') { if (confirm('Leave without saving your profile changes?')) blocker.proceed(); else blocker.reset() }
  }, [blocker])
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault() }
    addEventListener('beforeunload', warn)
    return () => removeEventListener('beforeunload', warn)
  }, [dirty])

  const reload = (r: Saved) => {
    qc.setQueryData(['profile'], r); setDraft(r.data); setBase(r.version_id)
    qc.invalidateQueries({ queryKey: ['profile-versions'] }); qc.invalidateQueries({ queryKey: keys.meta }); qc.invalidateQueries({ queryKey: ['job'] })
  }
  const save = useMutation({
    mutationFn: () => api<Saved>('/profile', { method: 'PUT', json: { data: draft, base_version_id: base } }),
    onSuccess: (r) => { reload(r); toast.success('Profile saved') },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) toast.error(e.message, { action: { label: 'Reload', onClick: () => { setDraft(null); qc.invalidateQueries({ queryKey: ['profile'] }) } } })
      else toastError(e)
    },
  })
  const { data: versions = [] } = useQuery({ queryKey: ['profile-versions'], queryFn: () => api<{ id: number; saved_at: string }[]>('/profile/versions'), enabled: history })
  const restore = (id: number) => api<Saved>(`/profile/versions/${id}/restore`, { json: {} })
    .then((r) => { reload(r); setHistory(false); toast.success('Older version restored') }, toastError)

  const bad = useMemo(() => (draft ? problemSections(problems, draft) : new Set<string>()), [problems, draft])
  if (!saved) return null
  if (!saved.data || !draft) return <PageHeader title="Profile" description="No profile yet. Import your files with flask import-files." />

  const sections = Object.keys(draft).filter((k) => !HIDDEN.has(k))
  const current = sections.includes(section) ? section : sections[0]
  const count = (v: Json) => (Array.isArray(v) ? v.length : isObj(v) ? null : null)

  return (
    <div className="mx-auto max-w-6xl pb-24">
      <PageHeader title="Profile" description="The facts every resume is built from. Fact statuses and skill tiers decide what counts as verified."
        actions={<>
          <Tabs value={mode} onValueChange={(m) => jsonValid && setMode(m as typeof mode)}><TabsList>
            <TabsTrigger value="form">Form</TabsTrigger><TabsTrigger value="json">Raw JSON</TabsTrigger>
          </TabsList></Tabs>
          <Button variant="outline" size="sm" className="bg-card" onClick={() => setHistory(true)}><History />History</Button>
        </>} />

      {mode === 'json' ? (
        <JsonEditor label="Profile JSON" value={draft} rows={34} problems={problems}
          onChange={(v, ok) => { setJsonValid(ok); if (ok && isObj(v as Json)) setDraft(v as Obj) }} />
      ) : (
        <div className="grid gap-6 md:grid-cols-[200px_minmax(0,1fr)]">
          <nav className="flex gap-1 overflow-x-auto md:flex-col" aria-label="Profile sections">
            {sections.map((k) => (
              <button key={k} type="button" onClick={() => setSection(k)}
                className={cn('flex items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[13.5px] whitespace-nowrap',
                  k === current ? 'bg-accent font-medium' : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground')}>
                <span className="flex-1">{sectionTitle(k)}</span>
                {count(draft[k]) !== null && <span className="text-muted-foreground text-xs tabular-nums">{count(draft[k])}</span>}
                {(bad.has(k) || (k === 'skillInventory' && SKILL_SECTIONS.some((x) => bad.has(x)))) && <span className="bg-bad size-1.5 rounded-full" aria-label="has problems" />}
              </button>
            ))}
          </nav>
          <section className="min-w-0">
            <h2 className="mb-3 text-[15px] font-semibold">{sectionTitle(current)}</h2>
            {current === 'skillInventory'
              ? <SkillsEditor key={base} profile={draft} problems={problems} onChange={setDraft} />
              : <ProfileField key={current} label={current} value={draft[current]} onChange={(v) => setDraft({ ...draft, [current]: v })} />}
          </section>
        </div>
      )}

      <div className={cn('bg-card/95 fixed right-0 bottom-0 left-0 z-20 border-t px-6 py-3 backdrop-blur transition-transform md:left-56',
        dirty || problems.length ? 'translate-y-0' : 'translate-y-full')}>
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3">
          {dirty && <span className="font-medium">Unsaved changes</span>}
          {problems.length > 0 && (
            <button type="button" className="text-bad text-[13px] underline-offset-2 hover:underline" onClick={() => setShowProblems(!showProblems)}>
              {problems.length} problem{problems.length > 1 && 's'} to fix before saving
            </button>
          )}
          <div className="ml-auto flex gap-2">
            <Button variant="ghost" disabled={!dirty} onClick={() => setDraft(saved.data)}>Discard changes</Button>
            <Button disabled={!dirty || problems.length > 0 || !jsonValid || save.isPending} onClick={() => save.mutate()}>
              {save.isPending && <Loader2 className="animate-spin" />}Save profile
            </Button>
          </div>
          {showProblems && problems.length > 0 && (
            <ul className="text-bad w-full list-disc space-y-0.5 pl-5 text-[13px]">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
          )}
        </div>
      </div>

      <DetailDrawer open={history} onClose={() => setHistory(false)} title="Profile history" description="Every save keeps the previous version. Restoring one saves it again as the newest.">
        <ul className="divide-y">
          {versions.map((v, i) => (
            <li key={v.id} className="flex items-center justify-between py-2 text-[13px]">
              <span>{dateTime(v.saved_at)}{i === 0 && <span className="text-muted-foreground"> · current</span>}</span>
              {i > 0 && (
                <ConfirmDialog trigger={<Button size="sm" variant="outline">Restore</Button>} title="Restore this version?"
                  description={`Your profile goes back to how it was on ${dateTime(v.saved_at)}. The current version stays in the history.`}
                  confirm="Restore this version" onConfirm={() => restore(v.id)} />
              )}
            </li>
          ))}
        </ul>
      </DetailDrawer>
    </div>
  )
}
