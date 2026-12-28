import { EllipsisVertical, Files, Library, Loader2, type LucideIcon, NotebookPen, Plus, Scissors, Wrench, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useParams } from 'react-router'
import { toast } from 'sonner'
import { api, slotPath } from '@/api/client'
import { useJob, useJobChange, useThemes } from '@/api/hooks'
import type { JobView, Theme } from '@/api/types'
import { EmptyState } from '@/components/EmptyState'
import { PhoneActionBar } from '@/components/PhoneActionBar'
import { PhoneBar } from '@/components/PhoneBar'
import { ResumePaper } from '@/components/ResumePaper'
import { ToolList } from '@/components/ToolList'
import { Button } from '@/components/ui/button'
import { Drawer } from '@/components/ui/drawer'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ApplicationChip } from '@/features/apply/ApplicationChip'
import { SendButton } from '@/features/apply/SendButton'
import { useFit } from '@/features/jobs/PageMeter'
import { DetailsPanel } from '@/features/workspace/DetailsPanel'
import { EditableItem } from '@/features/workspace/EditableItem'
import { EditPanel } from '@/features/workspace/EditPanel'
import { JobHeading } from '@/features/workspace/JobHeading'
import { JobNotices } from '@/features/workspace/JobNotices'
import { JobTools } from '@/features/workspace/JobTools'
import { KeywordPanel } from '@/features/workspace/KeywordPanel'
import { LibraryPanel, type LibraryFilter } from '@/features/workspace/LibraryPanel'
import { PostingSheet } from '@/features/workspace/PostingSheet'
import { ProfilePopover } from '@/features/workspace/ProfilePopover'
import { RemovableRow } from '@/features/workspace/RemovableRow'
import { ShortenPanel } from '@/features/workspace/ShortenPanel'
import { SimilarPanel } from '@/features/workspace/SimilarPanel'
import { TitlePicker } from '@/features/workspace/TitlePicker'
import { useTitleGuess } from '@/features/workspace/useTitleGuess'
import { keywordPattern } from '@/lib/keywords'
import { entryOf, type Preview, themeOf, withPreview } from '@/lib/resume'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'

type Tab = 'details' | 'shorten' | 'library' | 'similar'
/** The drawer that is open on a phone; `tab` has the panel of the tabs that was asked for. */
type PhoneDrawer = 'keywords' | 'tools' | 'tab' | null

export function JobPage() {
  const id = Number(useParams().id)
  const job = useJob(id)
  const themes = useThemes()
  const { data: view } = job
  const error = job.error ?? themes.error
  if (job.isLoading || themes.isLoading) return <div className="text-muted-foreground flex items-center gap-2"><Loader2 className="size-4 animate-spin" />Building the resume…</div>
  if (!view || !themes.data) return <EmptyState title="This job can't be shown">{error?.message}</EmptyState>
  return <Workspace key={id} view={view} themes={themes.data} />
}

/** The resume being tailored, with everything around it. On the PC the tools are above it and the panels beside it; on a phone
 *  the resume has the screen, and they open in drawers. */
function Workspace({ view, themes }: { view: JobView; themes: Theme[] }) {
  const { job, resume } = view
  const theme = themeOf(resume, themes)
  const change = useJobChange(job.id)
  const naming = useTitleGuess(view)
  const phone = usePhone()
  const [tab, setTab] = useState<Tab>('details')
  const [drawer, setDrawer] = useState<PhoneDrawer>(null)
  const [slot, setSlot] = useState<string | null>(null)
  const [marked, setMarked] = useState<string | null>(null)  // the keyword highlighted on the sheet
  const [libFilter, setLibFilter] = useState<LibraryFilter>({})
  // Text shown on the sheet before it is saved (the editor or the Shorten tab); downloading saves it first.
  const [preview, setPreview] = useState<Preview | null>(null)
  const previewed = useMemo(() => (preview ? withPreview(resume, preview.items) : resume), [resume, preview])
  // Linked short versions wait in reserve; past the length limit they take over from the bottom up.
  const reserve = useMemo(() => view.shorts.filter((s) => !preview?.items.some((p) => p.slot === s.slot)), [view.shorts, preview])
  const fit = useFit(previewed, reserve, view.options.shorten_over, theme)
  const shown = fit.resume

  const aliases = useMemo(() => new Map(view.keywords.map((k) => [k.keyword, k.aliases])), [view.keywords])
  const highlight = marked ? keywordPattern(marked, aliases.get(marked)) : null
  const patch = (json: object, opts?: { onSuccess?: () => void }) =>
    change.mutate(() => api<JobView>(`/jobs/${job.id}`, { method: 'PATCH', json }), opts)
  // Opening another tool closes the editor, which otherwise takes over the sidebar.
  const show = (t: Tab) => { setSlot(null); setTab(t); setDrawer('tab') }
  const library = (f: LibraryFilter) => { setLibFilter(f); show('library') }
  const closeEdit = (gone: (slot: string) => boolean) => { if (slot && gone(slot)) setSlot(null) }
  const removed = (message: string) => toast(message, { action: { label: 'Undo', onClick: () => patch({ removed: job.removed }) } })

  const remove = (s: string) => change.mutate(() => api<JobView>(`${slotPath(job.id, s)}/remove`, { json: {} }), {
    onSuccess: () => { closeEdit((x) => x === s); removed('Removed from this resume') },
  })
  // A whole entry (its entity id) or a skill category ("skills:<Category>").
  const hide = (key: string, message: string) => patch({ removed: [...job.removed, key] }, {
    onSuccess: () => { closeEdit((x) => x.startsWith(`${key}|`)); removed(message) },
  })
  const savePreview = () => (preview?.commit ? change.mutateAsync(preview.commit) : Promise.resolve())

  // On a phone a stray tap or swipe leaves the editor, so an edit that wasn't applied is only dropped after asking.
  const mayLeaveEdit = () => !phone || !preview?.commit || window.confirm('Drop this change? It was not applied.')
  const edit = (s: string) => { if (s !== slot && mayLeaveEdit()) setSlot(s) }
  // Marks a keyword and goes to the first place that has it.
  const find = (keyword: string) => {
    setMarked(keyword)
    setDrawer(null)
    requestAnimationFrame(() => document.querySelector('main mark.kw')?.scrollIntoView({ block: 'center', behavior: 'smooth' }))
  }

  const panels: Record<Tab, { label: string; icon: LucideIcon; body: React.ReactNode }> = {
    details: { label: 'Details', icon: NotebookPen, body: <DetailsPanel view={view} /> },
    shorten: { label: 'Shorten', icon: Scissors, body: <ShortenPanel view={view} /> },
    library: { label: 'Library', icon: Library, body: <LibraryPanel view={view} filter={libFilter} onFilter={setLibFilter} /> },
    similar: { label: 'Similar', icon: Files, body: <SimilarPanel view={view} /> },
  }
  const tools = <JobTools view={view} themes={themes} theme={theme} resume={shown} short={fit.used} beforeDownload={savePreview} />
  const send = <SendButton jobId={job.id} short={fit.used} application={job.application} beforeSend={savePreview} />
  const keywords = (
    <KeywordPanel resume={resume} pages={fit.pages} goal={view.options.page_goal} shortened={fit.used.length} onShorten={() => show('shorten')}
      active={marked} onHover={phone ? undefined : setMarked} onPick={phone ? find : undefined} onGap={(keyword) => library({ keyword })} />
  )
  const editor = slot && (
    <EditPanel key={slot} view={view} slot={slot} onDone={() => toast.success('Applied')} onClose={() => setSlot(null)}
      onRemove={slot === 'summary' ? undefined : () => remove(slot)} onPreview={setPreview} />
  )
  const paper = (
    <ResumePaper
      resume={shown}
      theme={theme}
      highlight={highlight}
      selected={slot}
      className="max-md:-mx-4 max-md:rounded-none"
      renderTitle={(content) => (
        <TitlePicker title={resume.title} posting={view.posting_title} options={view.title_options} busy={naming}
          onPick={(headline) => patch({ headline })}>{content}</TitlePicker>
      )}
      renderItem={(item, content) => (
        <EditableItem edited={item.slot in job.edits || !!item.added} selected={slot === item.slot} onEdit={() => edit(item.slot)}
          onRemove={item.slot === 'summary' ? undefined : () => remove(item.slot)}>
          {content}
        </EditableItem>
      )}
      renderEntryTitle={(entity, content) => (
        <RemovableRow label="Remove this entry from the resume" onRemove={() => hide(entity, 'Removed the entry')}>{content}</RemovableRow>
      )}
      renderSkill={(label, content) => (
        <RemovableRow label={`Remove ${label} from the resume`} onRemove={() => hide(`skills:${label}`, `Removed ${label}`)}>{content}</RemovableRow>
      )}
      renderEntryEnd={(entity) => (
        <ProfilePopover view={view} entity={entity} onLibrary={() => library({ entity })} trigger={
          <button type="button" className="mt-0.5 ml-5 flex items-center gap-1 font-sans text-xs text-[#2563eb] opacity-70 hover:opacity-100 max-md:py-2.5 max-md:pr-4 max-md:text-[13px]">
            <Plus className="size-3" />Add a bullet
          </button>
        } />
      )}
    />
  )

  if (phone) {
    const control = (name: PhoneDrawer) => ({ open: drawer === name, onOpenChange: (o: boolean) => setDrawer(o ? name : null) })
    return (
      <div className={cn('space-y-3', slot ? 'pb-[60svh]' : 'pb-14')}>
        {fit.measurer}
        <PhoneBar back="/jobs" title={[job.title, job.company].filter(Boolean).join(' · ')}>
          <Drawer title="This job" trigger={<Button variant="ghost" size="icon" aria-label="This job: notes, contacts and more"><EllipsisVertical className="size-5" /></Button>}>
            <div className="space-y-5">
              <JobHeading view={view} />
              {job.application && <p className="text-[13px]">Application: <ApplicationChip application={job.application} /></p>}
              <PostingSheet view={view} />
              {panels.details.body}
            </div>
          </Drawer>
        </PhoneBar>
        <JobNotices view={view} />
        {paper}

        <PhoneActionBar>
          {marked && (
            <Button variant="outline" size="sm" className="min-w-0 shrink" aria-label={`Stop marking ${marked}`} onClick={() => setMarked(null)}>
              <mark className="kw truncate">{marked}</mark><X />
            </Button>
          )}
          <Drawer {...control('keywords')} title="Keywords and length" trigger={
            <Button variant="ghost" size="sm" className={cn('text-[13px] tabular-nums', marked && 'hidden')} aria-label="Keywords and length">
              {resume.matched.length}/{resume.wanted.length} keywords · {fit.pages ?? '…'}/{view.options.page_goal} pp
            </Button>
          }>{keywords}</Drawer>
          <span className="flex-1" />
          <Drawer {...control('tools')} title="Tools" trigger={<Button variant="outline" size="icon" aria-label="Tools"><Wrench /></Button>}>
            <ToolList>
              {tools}
              {(['shorten', 'library', 'similar'] as const).map((t) => {
                const { label, icon: Icon, body } = panels[t]
                return <Drawer key={t} title={label} trigger={<Button variant="outline" className="bg-card"><Icon />{label}</Button>}>{body}</Drawer>
              })}
            </ToolList>
          </Drawer>
          {send}
        </PhoneActionBar>

        <Drawer {...control('tab')} title={panels[tab].label}>{panels[tab].body}</Drawer>
        <Drawer beside open={!!slot} title={(slot && entryOf(resume, slot)) || 'Professional summary'}
          onOpenChange={(open, details) => { if (open) return; if (mayLeaveEdit()) setSlot(null); else details.cancel() }}>
          {editor}
        </Drawer>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-[1320px]">
      {fit.measurer}
      <header className="mb-4 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <JobHeading view={view} />
          <div className="flex flex-wrap items-center gap-1.5"><PostingSheet view={view} />{tools}{send}</div>
        </div>
        <div className="bg-card rounded-lg border px-4 py-3">{keywords}</div>
        <JobNotices view={view} />
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
        {paper}
        <aside className="lg:sticky lg:top-4 lg:max-h-[calc(100svh-2rem-var(--dock))] lg:overflow-y-auto">
          {editor || (
            <Tabs value={tab} onValueChange={(t) => setTab(t as Tab)}>
              <TabsList className="w-full">
                {Object.entries(panels).map(([t, { label }]) => <TabsTrigger key={t} value={t}>{label}</TabsTrigger>)}
              </TabsList>
              <div className="pt-3">
                {Object.entries(panels).map(([t, { body }]) => <TabsContent key={t} value={t}>{body}</TabsContent>)}
              </div>
            </Tabs>
          )}
        </aside>
      </div>
    </div>
  )
}
