import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Bookmark, BookmarkMinus, BookmarkPlus, ExternalLink, Loader2, Star, Trash2, Undo2, Zap } from 'lucide-react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { api, ApiError } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { FeedResult, FeedStatus, JobView } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { ago } from '@/lib/feed'
import { JOB_TYPE_LABELS, LEVEL_LABELS, SOURCE_LABELS, TIER_LABELS, WORK_LABELS } from '@/lib/labels'
import { cn } from '@/lib/utils'

const TIER_TONES: Record<string, string> = {
  high: 'text-ok bg-ok/10 ring-ok/25', good: 'text-primary bg-primary/10 ring-primary/25',
  low: 'text-muted-foreground bg-muted ring-border', unknown: 'text-muted-foreground bg-muted ring-border',
}

function Tag({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cn('bg-muted text-muted-foreground inline-flex items-center gap-1 rounded px-1.5 py-px text-xs', className)}>{children}</span>
}

const shortList = (items: string[], n = 6) => items.slice(0, n).join(', ') + (items.length > n ? ` +${items.length - n}` : '')

/** Change a posting's status; the feed reloads. Removing offers Undo. */
function useFeedStatus() {
  const qc = useQueryClient()
  const set = useMutation({
    mutationFn: ({ id, status }: { id: string; status: FeedStatus }) => api('/feed/status', { json: { id, status: status || null } }),
    onSuccess: (_, { id, status }) => {
      qc.invalidateQueries({ queryKey: keys.feed })
      if (status === 'removed') toast('Removed from the feed', { action: { label: 'Undo', onClick: () => set.mutate({ id, status: '' }) } })
    },
    onError: toastError,
  })
  return set
}

/** Start a tracked job from the posting and open its resume; a posting already tracked opens that job. */
function useTailor() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ job }: FeedResult) => api<JobView>('/jobs', {
      json: { title: job.title, company: job.company, location: job.location, url: job.url, apply_url: job.apply_url, posting: job.description },
    }),
    onSuccess: (view) => { qc.invalidateQueries({ queryKey: keys.jobs }); navigate(`/jobs/${view.job.id}`) },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409 && typeof e.data.job_id === 'number') {
        toast('You already track this job')
        navigate(`/jobs/${e.data.job_id}`)
      } else toastError(e)
    },
  })
}

/** One posting: what it is, how well the resume fits it, and what to do with it. */
export function FeedCard({ result }: { result: FeedResult }) {
  const { job, score, status } = result
  const setStatus = useFeedStatus()
  const tailor = useTailor()
  const place = job.city && job.region && job.city !== job.region ? `${job.city} (${job.region})` : job.city || job.region
  const meta = [
    job.posted_at && `posted ${ago(job.posted_at)}`, `found ${ago(job.found_at)}`, place,
    WORK_LABELS[job.work_model], LEVEL_LABELS[job.seniority], JOB_TYPE_LABELS[job.employment_type],
    job.min_years ? `${job.min_years}+ years` : '', job.language === 'he' ? 'Hebrew' : '',
  ].filter(Boolean)

  return (
    <article className="bg-card space-y-2.5 rounded-lg border p-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 space-y-1.5">
          <div>
            <h3 className="leading-snug font-semibold" dir="auto">{job.title}</h3>
            <p className="text-muted-foreground text-[13px]" dir="auto">{[job.company, job.location].filter(Boolean).join(' · ')}</p>
          </div>
          <div className="flex flex-wrap gap-1">
            <Tag>{SOURCE_LABELS[job.source] ?? job.source}</Tag>
            {job.also_at.map((a) => <Tag key={a.id}>also on {SOURCE_LABELS[a.source] ?? a.source}</Tag>)}
            {job.is_new && <Tag className="bg-warn/10 text-warn">New</Tag>}
            {job.category && job.category !== 'Other' && <Tag className="bg-primary/8 text-primary">{job.category}</Tag>}
            {score.role && <Tag className="bg-edit/10 text-edit">{score.role}</Tag>}
            {status === 'saved' && <Tag className="bg-ok/10 text-ok"><Bookmark className="size-3" />Saved</Tag>}
          </div>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          {score.percent !== null && <span className="text-2xl font-semibold tabular-nums">{score.percent}%</span>}
          <span className={cn('rounded px-1.5 py-px text-xs font-medium ring-1 ring-inset', TIER_TONES[score.tier])}>{TIER_LABELS[score.tier]}</span>
          {score.recommended && <span className="text-ok inline-flex items-center gap-1 text-xs font-medium"><Star className="size-3" />Recommended</span>}
        </div>
      </div>

      <p className="text-muted-foreground text-xs">{meta.join(' · ')}</p>
      {(score.matched.length > 0 || score.missing.length > 0) && (
        <p className="text-[13px]">
          <span className="font-medium">Fits you:</span> {score.matched.length ? shortList(score.matched) : 'none of its keywords'}
          {score.missing.length > 0 && <> · <span className="font-medium">Missing:</span> {shortList(score.missing)}</>}
        </p>
      )}

      <Collapsible>
        <CollapsibleTrigger className="text-primary text-[13px] hover:underline">Description</CollapsibleTrigger>
        <CollapsibleContent>
          <p className="bg-muted/40 mt-2 max-h-96 overflow-auto rounded-md p-3 text-[13px] whitespace-pre-wrap" dir="auto">
            {job.description || '(the board sent no description)'}
          </p>
        </CollapsibleContent>
      </Collapsible>

      <div className="flex flex-wrap items-center gap-1.5 pt-1">
        <Button size="sm" disabled={tailor.isPending} onClick={() => tailor.mutate(result)}>
          {tailor.isPending ? <Loader2 className="animate-spin" /> : <Zap />}Tailor resume
        </Button>
        {status === 'saved' ? (
          <Button size="sm" variant="outline" className="bg-card" onClick={() => setStatus.mutate({ id: job.id, status: '' })}><BookmarkMinus />Unsave</Button>
        ) : (
          <Button size="sm" variant="outline" className="bg-card" onClick={() => setStatus.mutate({ id: job.id, status: 'saved' })}><BookmarkPlus />Save</Button>
        )}
        {job.url && (
          <Button size="sm" variant="outline" className="bg-card" asChild>
            <a href={job.url} target="_blank" rel="noreferrer"><ExternalLink />Open posting</a>
          </Button>
        )}
        <span className="flex-1" />
        {status === 'removed' ? (
          <Button size="sm" variant="ghost" onClick={() => setStatus.mutate({ id: job.id, status: '' })}><Undo2 />Restore</Button>
        ) : (
          <Button size="sm" variant="ghost" title="Hide this job from the feed. Show → Removed brings it back."
            onClick={() => setStatus.mutate({ id: job.id, status: 'removed' })}><Trash2 />Remove</Button>
        )}
      </div>
    </article>
  )
}
