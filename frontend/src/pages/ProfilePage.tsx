import { useQuery } from '@tanstack/react-query'
import { AlertCircle, Braces, Check, History, Loader2, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useBlocker, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { toastError } from '@/api/hooks'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DetailDrawer } from '@/components/DetailDrawer'
import { EmptyState } from '@/components/EmptyState'
import { Flyout } from '@/components/Flyout'
import { JsonEditor } from '@/components/JsonEditor'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { DraftFromText } from '@/features/profile/DraftFromText'
import { EntryDetail } from '@/features/profile/EntryDetail'
import { NewEntryForm } from '@/features/profile/NewEntryForm'
import { ObjectFields, ProfileField } from '@/features/profile/ProfileField'
import { ProfileList } from '@/features/profile/ProfileList'
import { SkillsEditor } from '@/features/profile/SkillsEditor'
import { type SavedProfile, type SaveStatus, useProfileDraft } from '@/features/profile/useProfileDraft'
import { dateTime } from '@/lib/format'
import { isObj, type Json, mentionsEntry, type Obj, sectionTitle } from '@/lib/profile'
import { ENTRY_SECTIONS, entryHeadline, SECTIONS } from '@/lib/profileSections'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'

/** What a list item key names: an entry (`work:dell`), a new-entry form (`new:work`) or a section (`basics`). */
function parseItem(item: string) {
  const [head, ...rest] = item.split(':')
  const id = rest.join(':')
  if (head === 'new' && SECTIONS[id]) return { kind: 'new' as const, section: id }
  if ((ENTRY_SECTIONS as readonly string[]).includes(head) && id) return { kind: 'entry' as const, section: head, id }
  return { kind: 'section' as const, section: item }
}

export function ProfilePage() {
  const p = useProfileDraft()
  const { draft, problems, status } = p
  const [params, setParams] = useSearchParams()
  const item = params.get('item') ?? ''
  const phone = usePhone()  // where the list and what is picked from it are screens of their own
  const select = (key: string) => setParams(key ? { item: key } : {}, { preventScrollReset: !phone })
  const [json, setJson] = useState(false)
  const [jsonValid, setJsonValid] = useState(true)
  const [history, setHistory] = useState(false)

  // Leaving with changes that can't be saved asks first; ones waiting to be saved are saved on the way out.
  const unsaved = status === 'invalid' || status === 'error'
  const blocker = useBlocker(unsaved)
  useEffect(() => {
    if (blocker.state === 'blocked') { if (confirm('Your last changes are not saved. Leave anyway?')) blocker.proceed(); else blocker.reset() }
  }, [blocker])
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (status !== 'saved') e.preventDefault() }
    addEventListener('beforeunload', warn)
    return () => removeEventListener('beforeunload', warn)
  }, [status])

  const { data: versions = [] } = useQuery({ queryKey: ['profile-versions'], queryFn: () => api<{ id: number; saved_at: string }[]>('/profile/versions'), enabled: history })
  const restore = (id: number) => api<SavedProfile>(`/profile/versions/${id}/restore`, { json: {} })
    .then((r) => { p.load(r); setHistory(false); toast.success('Older version restored') }, toastError)

  if (!p.saved) return null
  if (!p.saved.data || !draft) return <PageHeader title="Profile" description="No profile yet. Import your files with flask import-files." />

  const current = parseItem(item || 'basics')
  const entries = (section: string): Obj[] => (Array.isArray(draft[section]) ? (draft[section] as Json[]).filter(isObj) : [])
  const setSection = (section: string) => (v: Json) => p.update((d) => ({ ...d, [section]: v }))

  const detail = () => {
    if (item === 'add-from-text') {
      return <DraftFromText profile={draft} onApply={(next, firstId, count) => {
        p.updateWithUndo(next, `Added ${count} ${count === 1 ? 'suggestion' : 'suggestions'}`)
        select(firstId)
      }} />
    }
    if (current.kind === 'new') {
      return <NewEntryForm key={current.section} section={current.section} profile={draft} onCancel={() => select('')}
        onAdd={(next, id) => { p.update(next); select(`${current.section}:${id}`); toast.success(`${sectionTitle(SECTIONS[current.section].singular)} added`) }} />
    }
    if (current.kind === 'entry') {
      const entry = entries(current.section).find((e) => e.id === current.id)
      if (!entry) return <EmptyState title="Not in your profile">It may have been deleted. Pick something from the list.</EmptyState>
      const replace = (next: Obj | null) => (d: Obj) => ({ ...d, [current.section]: entries(current.section).flatMap((e) => (e.id === current.id ? (next ? [next] : []) : [e])) })
      return <EntryDetail key={item} section={current.section} entry={entry} problems={problems.filter((x) => mentionsEntry(x, current.id))}
        onChange={(next, undo) => (undo ? p.updateWithUndo(replace(next), undo) : p.update(replace(next)))}
        onDelete={() => { p.updateWithUndo(replace(null), `Deleted ${entryHeadline(current.section, entry).title}`); select('') }} />
    }
    const section = current.section
    if (section === 'skills') return <><Title>Skills and soft skills</Title><SkillsEditor profile={draft} problems={problems} onChange={p.update} /></>
    if (!(section in draft)) return <EmptyState title="Not in your profile">Pick something from the list.</EmptyState>
    const value = draft[section]
    const title = sectionTitle(section)
    return (
      <>
        <Title>{title}</Title>
        {isObj(value)
          ? <ObjectFields value={value} onChange={setSection(section)} section={section} />
          : <ProfileField label={title} value={value} onChange={setSection(section)} section={section} kind={section === 'languages' ? 'table' : undefined}
              columns={section === 'languages' ? ['language', 'fluency', 'he'] : undefined} />}
      </>
    )
  }

  return (
    <div className="mx-auto max-w-6xl pb-16">
      <PageHeader title="Profile" description="The facts every resume is built from. Changes save on their own."
        back={item && '/profile'}
        status={<SaveState status={status} problems={problems} onRetry={p.saveNow} onShow={(id) => select(id)} profile={draft} />}
        more={<>
          <Button variant="outline" size="sm" className="bg-card" onClick={() => { setJson(false); select('add-from-text') }}><Sparkles />Add from text</Button>
          <Button variant="outline" size="sm" className="bg-card" onClick={() => setHistory(true)}><History />History</Button>
          <Button variant="ghost" size="sm" disabled={json && !jsonValid} onClick={() => setJson(!json)}><Braces />{json ? 'Back to forms' : 'Edit as JSON'}</Button>
        </>} />

      {json ? (
        <JsonEditor label="Profile JSON" value={draft} rows={34} problems={problems}
          onChange={(v, ok) => { setJsonValid(ok); if (ok && isObj(v as Json)) p.update(v as Obj) }} />
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 md:grid-cols-[280px_minmax(0,1fr)]">
          <ProfileList profile={draft} problems={problems} selected={item || (phone ? '' : 'basics')} onSelect={select} onAdd={(section) => select(`new:${section}`)}
            className={cn(item && 'max-md:hidden')} />
          <section className={cn('min-w-0', !item && 'max-md:hidden')} aria-live="polite">
            {detail()}
          </section>
        </div>
      )}

      <DetailDrawer open={history} onClose={() => setHistory(false)} title="Profile history"
        description="Changes made close together are kept as one version, at least every ten minutes. Restoring a version saves it again as the newest.">
        <ul className="divide-y">
          {versions.map((v, i) => (
            <li key={v.id} className="flex items-center justify-between py-2 text-[13px]">
              <span>{dateTime(v.saved_at)}{i === 0 && <span className="text-muted-foreground">, current</span>}</span>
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

function Title({ children }: { children: React.ReactNode }) {
  return <h2 className="mb-4 text-lg font-semibold tracking-tight">{children}</h2>
}

/** Whether your changes are saved; when they can't be, what to fix (each problem about an entry opens it). */
function SaveState({ status, problems, onRetry, onShow, profile }: {
  status: SaveStatus; problems: string[]; onRetry: () => void; onShow: (item: string) => void; profile: Obj
}) {
  const text = 'flex items-center gap-1.5 text-[13px]'
  if (status === 'saved') return <span className={cn(text, 'text-muted-foreground')}><Check className="text-ok size-4" />Saved</span>
  if (status === 'pending' || status === 'saving') return <span className={cn(text, 'text-muted-foreground')}><Loader2 className="size-4 animate-spin" />Saving…</span>
  if (status === 'error') return <span className={cn(text, 'text-bad')}><AlertCircle className="size-4" />Not saved<Button size="sm" variant="outline" className="bg-card ml-1" onClick={onRetry}>Try again</Button></span>
  const itemFor = (problem: string) => {
    for (const section of ENTRY_SECTIONS) {
      const e = (Array.isArray(profile[section]) ? profile[section] as Json[] : []).filter(isObj).find((x) => mentionsEntry(problem, String(x.id)))
      if (e) return `${section}:${e.id}`
    }
    return problem.startsWith('Skill ') || problem.includes('skillInventory') ? 'skills' : problem.startsWith('languages') ? 'languages' : problem.startsWith('basics') ? 'basics' : ''
  }
  return (
    <Flyout title="Not saved" align="end" className="w-96" trigger={
      <Button variant="ghost" size="sm" className="text-bad"><AlertCircle />Not saved<span className="max-md:sr-only">: {problems.length} {problems.length === 1 ? 'problem' : 'problems'}</span></Button>
    }>
      <div className="space-y-2 text-[13px]">
        <p className="text-muted-foreground">Fix these and your changes save on their own.</p>
        <ul className="space-y-1">
          {problems.map((problem) => {
            const target = itemFor(problem)
            return <li key={problem}>{target
              ? <button type="button" className="text-bad text-left underline-offset-2 hover:underline" onClick={() => onShow(target)}>{problem}</button>
              : <span className="text-bad">{problem}</span>}</li>
          })}
        </ul>
      </div>
    </Flyout>
  )
}
