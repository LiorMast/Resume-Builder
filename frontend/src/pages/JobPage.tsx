import { Loader2, Plus, Save, Scissors, Undo2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'
import { api, qs, slotPath } from '@/api/client'
import { useJob, useJobChange, useThemes } from '@/api/hooks'
import type { JobView, Theme } from '@/api/types'
import { EmptyState } from '@/components/EmptyState'
import { InlineEdit } from '@/components/InlineEdit'
import { KeywordChips } from '@/components/KeywordChips'
import { ResumePaper } from '@/components/ResumePaper'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { SendButton } from '@/features/apply/SendButton'
import { CoverageBar } from '@/features/jobs/CoverageBar'
import { PageMeter, useFit } from '@/features/jobs/PageMeter'
import { DownloadButtons } from '@/features/resumes/DownloadButtons'
import { DefaultThemeButton } from '@/features/themes/DefaultThemeButton'
import { DetailsPanel } from '@/features/workspace/DetailsPanel'
import { EditableItem } from '@/features/workspace/EditableItem'
import { EditPanel } from '@/features/workspace/EditPanel'
import { LibraryPanel, type LibraryFilter } from '@/features/workspace/LibraryPanel'
import { OptionsPopover } from '@/features/workspace/OptionsPopover'
import { PostingSheet } from '@/features/workspace/PostingSheet'
import { ProfilePopover } from '@/features/workspace/ProfilePopover'
import { RemovableRow } from '@/features/workspace/RemovableRow'
import { ShortenPanel } from '@/features/workspace/ShortenPanel'
import { SimilarPanel } from '@/features/workspace/SimilarPanel'
import { ThemePicker } from '@/features/workspace/ThemePicker'
import { TitlePicker } from '@/features/workspace/TitlePicker'
import { useTitleGuess } from '@/features/workspace/useTitleGuess'
import { VersionsMenu } from '@/features/workspace/VersionsMenu'
import { keywordPattern } from '@/lib/keywords'
import { type Preview, themeOf, withPreview } from '@/lib/resume'
import { useQueryClient } from '@tanstack/react-query'
import { keys } from '@/api/hooks'

type Tab = 'details' | 'shorten' | 'library' | 'similar'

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

function Workspace({ view, themes }: { view: JobView; themes: Theme[] }) {
  const { job, resume } = view
  const theme = themeOf(resume, themes)
  const change = useJobChange(job.id)
  const naming = useTitleGuess(view)
  const qc = useQueryClient()
  const [tab, setTab] = useState<Tab>('details')
  const [slot, setSlot] = useState<string | null>(null)
  const [hover, setHover] = useState<string | null>(null)
  const [libFilter, setLibFilter] = useState<LibraryFilter>({})
  // Text shown on the sheet before it is saved (the editor or the Shorten tab); downloading saves it first.
  const [preview, setPreview] = useState<Preview | null>(null)
  const previewed = useMemo(() => (preview ? withPreview(resume, preview.items) : resume), [resume, preview])
  // Linked short versions wait in reserve; past the length limit they take over from the bottom up.
  const reserve = useMemo(() => view.shorts.filter((s) => !preview?.items.some((p) => p.slot === s.slot)), [view.shorts, preview])
  const fit = useFit(previewed, reserve, view.options.shorten_over, theme)
  const shown = fit.resume

  const aliases = useMemo(() => new Map(view.keywords.map((k) => [k.keyword, k.aliases])), [view.keywords])
  const highlight = hover ? keywordPattern(hover, aliases.get(hover)) : null
  const patch = (json: object, opts?: { onSuccess?: () => void }) =>
    change.mutate(() => api<JobView>(`/jobs/${job.id}`, { method: 'PATCH', json }), opts)
  // Opening another tool closes the editor, which otherwise takes over the sidebar.
  const show = (t: Tab) => { setSlot(null); setTab(t) }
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

  return (
    <div className="mx-auto max-w-[1320px]">
      <header className="mb-4 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <InlineEdit value={job.title} required placeholder="Job title" onSave={(title) => patch({ title })} className="text-xl font-semibold tracking-tight" />
            <div className="text-muted-foreground flex flex-wrap items-center gap-x-1">
              <InlineEdit value={job.company} placeholder="Company" onSave={(company) => patch({ company })} />
              <span>·</span>
              <InlineEdit value={job.location} placeholder="Location" onSave={(location) => patch({ location })} />
              {job.links.map((l) => (
                <a key={l.id} href={l.url} target="_blank" rel="noreferrer" className="text-primary ml-2 text-[13px] hover:underline">{l.host}</a>
              ))}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <PostingSheet view={view} />
            <ThemePicker resume={shown} themes={themes} value={theme.id} onPick={(id) => patch({ options: { ...view.options, theme: id } })} footer={<>
              <span className="mr-auto text-[13px] font-medium" dir="auto">{theme.name}</span>
              <DefaultThemeButton theme={theme} />
              <Button asChild size="sm" variant="outline" className="bg-card"><Link to={`/themes/${theme.id}?job=${job.id}`}>Edit this theme</Link></Button>
            </>} />
            <OptionsPopover view={view} />
            <ProfilePopover view={view} trigger={<Button variant="outline" size="sm" className="bg-card"><Plus />Add from profile</Button>} />
            <VersionsMenu view={view} />
            <Button variant="outline" size="sm" className="bg-card" onClick={() =>
              api(`/jobs/${job.id}/versions`, { json: { short: fit.used } }).then(() => { toast.success('Version saved'); qc.invalidateQueries({ queryKey: keys.versions }); qc.invalidateQueries({ queryKey: keys.jobs }) })}>
              <Save />Save version
            </Button>
            <DownloadButtons path={`/jobs/${job.id}/download`} query={qs({ short: fit.used })} beforeDownload={savePreview} />
            <SendButton jobId={job.id} short={fit.used} application={job.application} beforeSend={savePreview} />
          </div>
        </div>

        <div className="bg-card flex flex-wrap items-start gap-x-6 gap-y-2 rounded-lg border px-4 py-3">
          <div className="space-y-1.5 pt-0.5">
            <CoverageBar matched={resume.matched.length} wanted={resume.wanted.length} />
            <div className="flex items-center gap-1">
              {fit.measurer}
              <PageMeter pages={fit.pages} goal={view.options.page_goal} shortened={fit.used.length} />
              <Button size="xs" variant="ghost" onClick={() => show('shorten')}><Scissors />Shorten</Button>
            </div>
          </div>
          <div className="min-w-0 flex-1 space-y-1.5">
            <KeywordChips keywords={resume.matched} tone="matched" active={hover} onHover={setHover} />
            {resume.gaps.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-muted-foreground text-xs">Not in the resume yet:</span>
                <KeywordChips keywords={resume.gaps} tone="gap" onClick={(k) => library({ keyword: k })} />
              </div>
            )}
            {!resume.wanted.length && <p className="text-muted-foreground text-[13px]">No dictionary keywords found in the posting. Check it under Posting.</p>}
          </div>
        </div>

        {job.base_version_id && (
          <p className="bg-primary/8 flex flex-wrap items-center justify-between gap-2 rounded-md px-3 py-2 text-[13px]">
            This resume started from a saved version, re-scored for this posting.
            <Button size="sm" variant="ghost" onClick={() => change.mutate(() => api<JobView>(`/jobs/${job.id}/base`, { json: { version_id: null } }))}>
              <Undo2 />Back to the generated resume
            </Button>
          </p>
        )}
        {view.hidden.length > 0 && (
          <div className="bg-muted/60 flex flex-wrap items-center gap-1.5 rounded-md px-3 py-2 text-[13px]">
            <span className="text-muted-foreground">Removed from this resume:</span>
            {view.hidden.map((h) => (
              <Button key={h.key} size="xs" variant="outline" className="bg-card" title="Put it back"
                onClick={() => patch({ removed: job.removed.filter((k) => k !== h.key) })}>
                <Undo2 />{h.label}
              </Button>
            ))}
          </div>
        )}
        {view.stale_edits.length > 0 && (
          <p className="bg-warn/10 flex flex-wrap items-center justify-between gap-2 rounded-md px-3 py-2 text-[13px]">
            {view.stale_edits.length} of your edits no longer have a place: the library or profile changed under them.
            <Button size="sm" variant="ghost" onClick={() => Promise.all(view.stale_edits.map((s) => api(slotPath(job.id, s), { method: 'DELETE' })))
              .then(() => qc.invalidateQueries({ queryKey: keys.job(job.id) }))}>Discard them</Button>
          </p>
        )}
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
        <ResumePaper
          resume={shown}
          theme={theme}
          highlight={highlight}
          selected={slot}
          renderTitle={(content) => (
            <TitlePicker title={resume.title} posting={view.posting_title} options={view.title_options} busy={naming}
              onPick={(headline) => patch({ headline })}>{content}</TitlePicker>
          )}
          renderItem={(item, content) => (
            <EditableItem edited={item.slot in job.edits || !!item.added} onEdit={() => setSlot(item.slot)}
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
              <button type="button" className="mt-0.5 ml-5 flex items-center gap-1 font-sans text-xs text-[#2563eb] opacity-70 hover:opacity-100">
                <Plus className="size-3" />Add a bullet
              </button>
            } />
          )}
        />

        <aside className="lg:sticky lg:top-4 lg:max-h-[calc(100svh-2rem)] lg:overflow-y-auto">
          {slot ? (
            <EditPanel key={slot} view={view} slot={slot} onDone={() => toast.success('Applied')} onClose={() => setSlot(null)} onPreview={setPreview} />
          ) : (
            <Tabs value={tab} onValueChange={(t) => setTab(t as Tab)}>
              <TabsList className="w-full">
                <TabsTrigger value="details">Details</TabsTrigger>
                <TabsTrigger value="shorten">Shorten</TabsTrigger>
                <TabsTrigger value="library">Library</TabsTrigger>
                <TabsTrigger value="similar">Similar</TabsTrigger>
              </TabsList>
              <div className="pt-3">
                <TabsContent value="details"><DetailsPanel view={view} /></TabsContent>
                <TabsContent value="shorten"><ShortenPanel view={view} /></TabsContent>
                <TabsContent value="library"><LibraryPanel view={view} filter={libFilter} onFilter={setLibFilter} /></TabsContent>
                <TabsContent value="similar"><SimilarPanel view={view} /></TabsContent>
              </div>
            </Tabs>
          )}
        </aside>
      </div>
    </div>
  )
}
