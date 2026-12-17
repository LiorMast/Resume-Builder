import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Loader2, RefreshCw, Settings2, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useFeedFetch, useFeedSearch } from '@/api/hooks'
import type { FeedFetchStatus, FeedShow, FeedSort } from '@/api/types'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { EmptyState } from '@/components/EmptyState'
import { SearchInput } from '@/components/FilterBar'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { AddPostingDialog } from '@/features/feed/AddPostingDialog'
import { FeedCard } from '@/features/feed/FeedCard'
import { FilterChips } from '@/features/feed/FilterChips'
import { FilterPanel } from '@/features/feed/FilterPanel'
import { useFeedView } from '@/features/feed/useFeedView'
import { dateTime } from '@/lib/format'
import { SHOW_LABELS, SORT_LABELS } from '@/lib/labels'

const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`

function FetchButton({ disabled }: { disabled: boolean }) {
  const qc = useQueryClient()
  const { data: status } = useFeedFetch()
  const start = useMutation({
    mutationFn: () => api<FeedFetchStatus>('/feed/fetch', { json: {} }),
    onSuccess: (s) => qc.setQueryData(keys.feedFetch, s),
    onError: toastError,
  })
  const running = !!status?.running || start.isPending

  // When a fetch this page watched finishes, say what it brought and show the new jobs.
  const wasRunning = useRef(false)
  useEffect(() => {
    if (!status) return
    if (wasRunning.current && !status.running) {
      const r = status.result
      if (r) {
        toast.success(`${plural(r.fetched, 'open job')} fetched: ${r.added} new, ${r.updated} updated`,
          { description: r.pruned ? `${plural(r.pruned, 'closed job')} removed. ${r.total.toLocaleString()} in the pool.` : undefined })
      } else toast.error(status.error || 'Fetching failed.')
      qc.invalidateQueries({ queryKey: keys.feed })
    }
    wasRunning.current = status.running
  }, [status, qc])

  return (
    <Button disabled={disabled || running} onClick={() => start.mutate()}
      title={disabled ? 'Add companies on the Job search setup page first.' : undefined}>
      {running ? <Loader2 className="animate-spin" /> : <RefreshCw />}{running ? 'Fetching…' : 'Fetch now'}
    </Button>
  )
}

/** While a fetch runs: how far it got, and the companies being read right now. */
function FetchProgress() {
  const { data: s } = useFeedFetch()
  if (!s?.running) return null
  const pct = s.total ? Math.round((100 * s.done) / s.total) : 0
  return (
    <div className="mb-4 space-y-1.5">
      <div role="progressbar" aria-label="Fetching jobs" aria-valuenow={pct} className="bg-muted h-1.5 overflow-hidden rounded-full">
        <div className="bg-primary h-full rounded-full transition-[width] duration-500" style={{ width: `${pct}%` }} />
      </div>
      <p className="text-muted-foreground text-[13px]">
        {s.total ? `${s.done} of ${plural(s.total, 'company', 'companies')}` : 'Starting'}
        {s.current.length > 0 && <> · reading <span className="text-foreground" dir="auto">{s.current.join(', ')}</span></>}
      </p>
    </div>
  )
}

export function FeedPage() {
  const view = useFeedView()
  const { data: answer, isFetching } = useFeedSearch({ facets: view.facets, show: view.show, sort: view.sort, page: view.page })
  // The text search waits for a pause in typing before it asks again; removing its chip empties the box.
  const [q, setQ] = useState(view.facets.query)
  const [lastQuery, setLastQuery] = useState(view.facets.query)
  if (lastQuery !== view.facets.query) { setLastQuery(view.facets.query); setQ(view.facets.query) }
  useEffect(() => {
    if (q === view.facets.query) return
    const t = setTimeout(() => view.setFacets({ ...view.facets, query: q }), 300)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q])

  const errors = Object.entries(answer?.errors ?? {})
  const goTo = (page: number) => { view.setPage(page); window.scrollTo({ top: 0 }) }
  const setup = <Button variant="ghost" asChild><Link to="/feed/setup"><Settings2 />Job search setup</Link></Button>

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader title="Job feed"
        description="Open jobs from the companies you follow, filtered by your search profile and scored by how many of each posting's keywords your resume backs up."
        actions={<>{setup}<AddPostingDialog /><FetchButton disabled={!answer?.n_companies} /></>} />

      {answer && (
        <p className="text-muted-foreground -mt-3 mb-4 text-[13px]">
          {plural(answer.pool_size, 'job')} in the pool · {plural(answer.n_companies, 'company', 'companies')} followed ·{' '}
          {answer.fetched_at ? `last fetched ${dateTime(answer.fetched_at)}` : 'never fetched'}
        </p>
      )}
      <FetchProgress />
      {errors.length > 0 && (
        <Collapsible className="bg-warn/10 mb-4 rounded-md px-3 py-2 text-[13px]">
          <CollapsibleTrigger className="flex items-center gap-2 font-medium"><TriangleAlert className="text-warn size-4" />
            {plural(errors.length, 'company', 'companies')} could not be fetched
          </CollapsibleTrigger>
          <CollapsibleContent className="mt-2 space-y-1">
            {errors.map(([company, err]) => <p key={company}><b dir="auto">{company}</b>: <code className="text-xs">{err}</code></p>)}
            <p className="text-muted-foreground text-xs">Usually a wrong board name. Check it on the Job search setup page.</p>
          </CollapsibleContent>
        </Collapsible>
      )}

      {answer && answer.pool_size === 0 ? (
        <EmptyState title="No jobs yet" action={answer.n_companies ? undefined : setup}>
          {answer.n_companies
            ? 'Press Fetch now to get the open jobs of the companies you follow.'
            : 'Add the companies you want to follow on the Job search setup page, then fetch their open jobs. You can also add a posting by hand.'}
        </EmptyState>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[290px_minmax(0,1fr)]">
          <aside><FilterPanel view={view} answer={answer} /></aside>
          <section className="min-w-0 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <ChoiceSelect label="Show" value={view.show} options={SHOW_LABELS} onChange={(s) => view.setShow(s as FeedShow)} className="w-60" />
              <ChoiceSelect label="Sort by" value={view.sort} options={SORT_LABELS} onChange={(s) => view.setSort(s as FeedSort)} className="w-48" />
              <SearchInput value={q} onChange={setQ} placeholder="Title, company or any word in the posting" className="min-w-56 flex-1" />
            </div>
            <FilterChips facets={view.facets} onChange={view.setFacets} />
            {answer && !answer.can_score && (
              <p className="bg-bad/10 rounded-md px-3 py-2 text-[13px]">Scores need your profile or parts: without them no keyword counts as backed up, so every job scores 0%.</p>
            )}
            {answer && (view.show === 'feed' || view.show === 'new') && !answer.has_roles && (
              <p className="text-muted-foreground text-[13px]">No roles set, so every job title passes. Add roles on the <Link to="/feed/setup" className="text-primary hover:underline">Job search setup</Link> page to narrow the feed.</p>
            )}
            {answer && (
              <p className="text-muted-foreground flex items-center gap-2 text-[13px]">
                <span><b className="text-foreground">{plural(answer.total, 'job')}</b> of {answer.base_total.toLocaleString()} before the filter panel
                  {answer.hidden > 0 && `; ${answer.hidden.toLocaleString()} more hidden by your search profile`}
                  {' '}· the score is the share of the posting's keywords your resume backs up</span>
                {isFetching && <Loader2 className="size-3.5 animate-spin" />}
              </p>
            )}
            {answer?.total === 0 && (view.show === 'new' ? (
              <EmptyState title="No new jobs for you"
                action={<Button variant="outline" className="bg-card" onClick={() => view.setShow('feed')}>Show every job matching my profile</Button>}>
                {answer.base_total
                  ? `${plural(answer.base_total, 'new job')} fit your search profile, but the filter panel hides them. Remove a filter to see them.`
                  : 'Nothing that fits your search profile was found in the past two days. Press Fetch now to check the companies you follow again.'}
              </EmptyState>
            ) : (
              <EmptyState title="Nothing matches these filters">Remove a filter, widen Posted, or turn on Keep jobs that don't say.</EmptyState>
            ))}
            {answer?.results.map((r) => <FeedCard key={r.job.id} result={r} />)}
            {answer && answer.n_pages > 1 && (
              <div className="flex items-center justify-center gap-3 pt-2">
                <Button size="sm" variant="outline" className="bg-card" disabled={answer.page === 0} onClick={() => goTo(answer.page - 1)}><ChevronLeft />Previous</Button>
                <span className="text-muted-foreground text-[13px]">Page {answer.page + 1} of {answer.n_pages}</span>
                <Button size="sm" variant="outline" className="bg-card" disabled={answer.page >= answer.n_pages - 1} onClick={() => goTo(answer.page + 1)}>Next<ChevronRight /></Button>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  )
}
