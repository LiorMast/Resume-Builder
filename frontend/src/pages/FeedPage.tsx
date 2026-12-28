import { ChevronLeft, ChevronRight, Loader2, Search, Settings2, TriangleAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useFeedSearch } from '@/api/hooks'
import type { FeedShow, FeedSort } from '@/api/types'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { EmptyState } from '@/components/EmptyState'
import { SearchInput } from '@/components/FilterBar'
import { LoadMore } from '@/components/LoadMore'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { AddPostingDialog } from '@/features/feed/AddPostingDialog'
import { BatchBar } from '@/features/feed/BatchBar'
import { FeedCard } from '@/features/feed/FeedCard'
import { FetchButton, FetchProgress } from '@/features/feed/FetchFeed'
import { FilterChips } from '@/features/feed/FilterChips'
import { FilterDrawer } from '@/features/feed/FilterDrawer'
import { FilterPanel } from '@/features/feed/FilterPanel'
import { useFeedView } from '@/features/feed/useFeedView'
import { useTicks } from '@/features/feed/useTicks'
import { ago } from '@/lib/feed'
import { dateTime, plural } from '@/lib/format'
import { SHOW_LABELS, SORT_LABELS } from '@/lib/labels'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'

/** The open jobs that fit. The PC pages through them beside the filter panel; a phone has the search box and the filters behind
 *  icons, and adds the next jobs at the end of the list. */
export function FeedPage() {
  const phone = usePhone()
  const view = useFeedView()
  const ticks = useTicks()
  const { data, isFetching, isFetchingNextPage, isFetchNextPageError, hasNextPage, fetchNextPage } =
    useFeedSearch({ facets: view.facets, show: view.show, sort: view.sort, page: view.page })
  const answer = data?.pages.at(-1)
  const [searching, setSearching] = useState(false)  // on a phone: the search box is open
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

  const search = <SearchInput value={q} onChange={setQ} placeholder="Title, company or any word in the posting" autoFocus={phone} className="min-w-56 flex-1" />
  const chips = <FilterChips facets={view.facets} onChange={view.setFacets} />

  return (
    <div className={cn('mx-auto max-w-7xl', ticks.ids.length > 0 && 'max-md:pb-14')}>
      <PageHeader title="Job feed"
        description="Open jobs from the companies you follow, filtered by your search profile and scored by how many of each posting's keywords your resume backs up."
        more={<>{setup}<AddPostingDialog /></>}
        actions={<>
          {phone && <Button variant="ghost" size="icon" aria-label="Search" aria-expanded={searching} onClick={() => setSearching(!searching)}><Search /></Button>}
          {phone && <FilterDrawer view={view} answer={answer} />}
          <FetchButton disabled={!answer?.n_companies} />
        </>} />

      {answer && !phone && (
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
          {!phone && <aside><FilterPanel view={view} answer={answer} /></aside>}
          <section className="min-w-0 space-y-3">
            {phone && searching && search}
            <div className="max-md:side-scroll flex flex-wrap items-center gap-2">
              <ChoiceSelect label="Show" value={view.show} options={SHOW_LABELS} onChange={(s) => view.setShow(s as FeedShow)} className="w-60 max-md:w-auto" />
              <ChoiceSelect label="Sort by" value={view.sort} options={SORT_LABELS} onChange={(s) => view.setSort(s as FeedSort)} className="w-48 max-md:w-auto" />
              {phone ? chips : search}
            </div>
            {!phone && chips}
            {answer && !answer.can_score && (
              <p className="bg-bad/10 rounded-md px-3 py-2 text-[13px]">Scores need your profile or parts: without them no keyword counts as backed up, so every job scores 0%.</p>
            )}
            {answer && (view.show === 'feed' || view.show === 'new') && !answer.has_roles && (
              <p className="text-muted-foreground text-[13px]">No roles set, so every job title passes. Add roles on the <Link to="/feed/setup" className="text-primary hover:underline">Job search setup</Link> page to narrow the feed.</p>
            )}
            {answer && (
              <p className="text-muted-foreground flex items-center gap-2 text-[13px]">
                {phone ? <span><b className="text-foreground">{plural(answer.total, 'job')}</b> · {answer.fetched_at ? `fetched ${ago(answer.fetched_at)}` : 'never fetched'}</span> : <span><b className="text-foreground">{plural(answer.total, 'job')}</b> of {answer.base_total.toLocaleString()} before the filter panel
                  {answer.hidden > 0 && `; ${answer.hidden.toLocaleString()} more hidden by your search profile`}
                  {' '}· the score is the share of the posting's keywords your resume backs up</span>}
                {isFetching && <Loader2 className="size-3.5 animate-spin" />}
              </p>
            )}
            <BatchBar ids={ticks.ids} onClear={ticks.clear} />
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
            {data?.pages.flatMap((p) => p.results).map((r) => (
              <FeedCard key={r.job.id} result={r} ticked={ticks.has(r.job.id)} onTick={(on) => ticks.toggle(r.job.id, on)} />
            ))}
            {phone && hasNextPage && (
              <LoadMore loading={isFetchingNextPage} failed={isFetchNextPageError} onMore={fetchNextPage}>Show more jobs</LoadMore>
            )}
            {!phone && answer && answer.n_pages > 1 && (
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
