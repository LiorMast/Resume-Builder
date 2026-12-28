import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Bookmark, BookmarkMinus, BookmarkPlus, ExternalLink, Loader2, Star, Trash2, Undo2, Zap } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { FeedResult, FeedStatus } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Drawer } from '@/components/ui/drawer'
import { ago } from '@/lib/feed'
import { JOB_TYPE_LABELS, LEVEL_LABELS, SOURCE_LABELS, TIER_LABELS, WORK_LABELS } from '@/lib/labels'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'
import { useTailor } from './useTailor'

const TIER_TONES: Record<string, string> = {
  high: 'text-ok bg-ok/10 ring-ok/25', good: 'text-primary bg-primary/10 ring-primary/25',
  low: 'text-muted-foreground bg-muted ring-border', unknown: 'text-muted-foreground bg-muted ring-border',
}

function Tag({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cn('bg-muted text-muted-foreground inline-flex items-center gap-1 rounded px-1.5 py-px text-xs', className)}>{children}</span>
}

const shortList = (items: string[], n: number) => items.slice(0, n).join(', ') + (items.length > n ? ` +${items.length - n}` : '')

/** Change a posting's status; the feed reloads. Removing offers Undo. */
function useFeedStatus(onRemoved: () => void) {
  const qc = useQueryClient()
  const set = useMutation({
    mutationFn: ({ id, status }: { id: string; status: FeedStatus }) => api('/feed/status', { json: { id, status: status || null } }),
    onSuccess: (_, { id, status }) => {
      qc.invalidateQueries({ queryKey: keys.feed })
      if (status !== 'removed') return
      onRemoved()
      toast('Removed from the feed', { action: { label: 'Undo', onClick: () => set.mutate({ id, status: '' }) } })
    },
    onError: toastError,
  })
  return set
}

/** A button that is only its icon on a phone, with its label read out. */
const Label = ({ children }: { children: string }) => <span className="max-md:sr-only">{children}</span>
const ICON = 'max-md:w-10 max-md:border-0 max-md:bg-transparent! max-md:shadow-none'

/** One posting: what it is, how well the resume fits it, and what to do with it. On a phone it is short, and a tap on it opens
 *  the rest in a drawer. */
export function FeedCard({ result, ticked, onTick }: {
  result: FeedResult
  /** Ticked to be sent in a batch. */
  ticked: boolean
  /** Ticks or unticks it, or does what `on` says. */
  onTick: (on?: boolean) => void
}) {
  const { job, score, status } = result
  const phone = usePhone()
  const [reading, setReading] = useState(false)
  const setStatus = useFeedStatus(() => onTick(false))
  const tailor = useTailor()
  const place = job.city && job.region && job.city !== job.region ? `${job.city} (${job.region})` : job.city || job.region
  const posted = job.posted_at && `posted ${ago(job.posted_at)}`
  const found = `found ${ago(job.found_at)}`
  const terms = [
    WORK_LABELS[job.work_model], LEVEL_LABELS[job.seniority], JOB_TYPE_LABELS[job.employment_type],
    job.min_years != null ? `${job.min_years}+ years` : '', job.language === 'he' ? 'Hebrew' : '',
  ]
  const line = (parts: string[]) => parts.filter(Boolean).join(' · ')
  const meta = line([posted, found, place, ...terms])
  const company = line([job.company, job.location])
  const description = job.description || '(the board sent no description)'

  const sources = <>
    <Tag>{SOURCE_LABELS[job.source] ?? job.source}</Tag>
    {job.also_at.map((a) => <Tag key={a.id}>also on {SOURCE_LABELS[a.source] ?? a.source}</Tag>)}
  </>
  const category = job.category && job.category !== 'Other' && <Tag className="bg-primary/8 text-primary">{job.category}</Tag>
  const fits = (n: number) => (score.matched.length > 0 || score.missing.length > 0) && (
    <p className="text-[13px]">
      <span className="font-medium">Fits you:</span> {score.matched.length ? shortList(score.matched, n) : 'none of its keywords'}
      {score.missing.length > 0 && <> · <span className="font-medium">Missing:</span> {shortList(score.missing, n)}</>}
    </p>
  )
  const tailorButton = (
    <Button size="sm" disabled={tailor.isPending} onClick={() => tailor.mutate({
      title: job.title, company: job.company, location: job.location, url: job.url, apply_url: job.apply_url, posting: job.description,
    })}>
      {tailor.isPending ? <Loader2 className="animate-spin" /> : <Zap />}Tailor resume
    </Button>
  )

  return (
    <article className="bg-card space-y-2.5 rounded-lg border p-4 max-md:space-y-1 max-md:px-3 max-md:pt-3 max-md:pb-1.5">
      <div className="space-y-2.5 max-md:relative max-md:space-y-1.5">
        <div className="flex items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-3">
            {/* On a phone its touch area is 40px, and lies above the title's, which covers the card. */}
            <Checkbox aria-label={`Tick ${job.title}`} checked={ticked} onCheckedChange={() => onTick()}
              className="bg-background relative z-10 mt-0.5 max-md:after:absolute max-md:after:-inset-[13px]" />
            <div className="min-w-0 space-y-1.5">
              <div>
                <h3 className="text-left leading-snug font-semibold" dir="auto">
                  {phone ? <button type="button" className="[text-align:inherit] after:absolute after:inset-0" onClick={() => setReading(true)}>{job.title}</button> : job.title}
                </h3>
                <p className="text-muted-foreground text-left text-[13px]" dir="auto">{company}</p>
              </div>
              <div className="flex flex-wrap gap-1 empty:hidden">
                {!phone && sources}
                {job.is_new && <Tag className="bg-warn/10 text-warn">New</Tag>}
                {!phone && category}
                {score.role && <Tag className="bg-edit/10 text-edit">{score.role}</Tag>}
                {status === 'saved' && <Tag className="bg-ok/10 text-ok"><Bookmark className="size-3" />Saved</Tag>}
              </div>
            </div>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1">
            {score.percent !== null && <span className="text-2xl font-semibold tabular-nums max-md:text-xl max-md:leading-6">{score.percent}%</span>}
            <span className={cn('rounded px-1.5 py-px text-xs font-medium ring-1 ring-inset', TIER_TONES[score.tier])}>{TIER_LABELS[score.tier]}</span>
            {score.recommended && <span className="text-ok inline-flex items-center gap-1 text-xs font-medium"><Star className="size-3" />Recommended</span>}
          </div>
        </div>

        <p className="text-muted-foreground text-xs max-md:truncate">{phone ? line([posted || found, ...terms]) : meta}</p>
        {fits(phone ? 3 : 6)}
      </div>

      {!phone && (
        <Collapsible>
          <CollapsibleTrigger className="text-primary text-[13px] hover:underline">Description</CollapsibleTrigger>
          <CollapsibleContent>
            <p className="bg-muted/40 mt-2 max-h-96 overflow-auto rounded-md p-3 text-[13px] whitespace-pre-wrap" dir="auto">{description}</p>
          </CollapsibleContent>
        </Collapsible>
      )}

      <div className="flex flex-wrap items-center gap-1.5 pt-1">
        {tailorButton}
        <span className="flex-1 md:hidden" />
        {status === 'saved' ? (
          <Button size="sm" variant="outline" className={cn('bg-card', ICON)} onClick={() => setStatus.mutate({ id: job.id, status: '' })}><BookmarkMinus /><Label>Unsave</Label></Button>
        ) : (
          <Button size="sm" variant="outline" className={cn('bg-card', ICON)} onClick={() => setStatus.mutate({ id: job.id, status: 'saved' })}><BookmarkPlus /><Label>Save</Label></Button>
        )}
        {job.url && (
          <Button size="sm" variant="outline" className={cn('bg-card', ICON)} asChild>
            <a href={job.url} target="_blank" rel="noreferrer"><ExternalLink /><Label>Open posting</Label></a>
          </Button>
        )}
        <span className="flex-1 max-md:hidden" />
        {status === 'removed' ? (
          <Button size="sm" variant="ghost" className={ICON} onClick={() => setStatus.mutate({ id: job.id, status: '' })}><Undo2 /><Label>Restore</Label></Button>
        ) : (
          <Button size="sm" variant="ghost" className={ICON} title="Hide this job from the feed. Show → Removed brings it back."
            onClick={() => setStatus.mutate({ id: job.id, status: 'removed' })}><Trash2 /><Label>Remove</Label></Button>
        )}
      </div>

      {phone && (
        <Drawer open={reading} onOpenChange={setReading} title={job.title} description={company} footer={<div className="grid">{tailorButton}</div>}>
          <div className="space-y-3">
            <p className="text-muted-foreground text-[13px]">{meta}</p>
            <div className="flex flex-wrap gap-1">{sources}{category}</div>
            {fits(20)}
            <p className="whitespace-pre-wrap" dir="auto">{description}</p>
          </div>
        </Drawer>
      )}
    </article>
  )
}
