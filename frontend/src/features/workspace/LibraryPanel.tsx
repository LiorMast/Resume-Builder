import { useQuery } from '@tanstack/react-query'
import { Copy, Plus, X } from 'lucide-react'
import { useState } from 'react'
import { api, qs, slotPath } from '@/api/client'
import { useJobChange } from '@/api/hooks'
import type { JobView, RankedPart } from '@/api/types'
import { FacetSelect } from '@/components/FilterBar'
import { PartCard } from '@/components/PartCard'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { sectionLabel, STATUSES } from '@/lib/labels'
import { toast } from 'sonner'

export interface LibraryFilter { keyword?: string; entity?: string }

/** Library sentences ranked by this posting's keywords; each with the one action that fits it. */
export function LibraryPanel({ view, filter, onFilter }: { view: JobView; filter: LibraryFilter; onFilter: (f: LibraryFilter) => void }) {
  const jobId = view.job.id
  const [statuses, setStatuses] = useState<string[]>([])
  const [onePerClaim, setOnePerClaim] = useState(true)
  const { data } = useQuery({
    queryKey: ['job-parts', jobId, filter.keyword, filter.entity, statuses, onePerClaim, view.job.updated_at],
    queryFn: () => api<{ total: number; parts: RankedPart[]; gaps: string[] }>(`/jobs/${jobId}/parts${qs({
      kw: filter.keyword ? [filter.keyword] : undefined, entity: filter.entity, status: statuses, one_per_claim: onePerClaim ? undefined : '0',
    })}`),
  })
  const change = useJobChange(jobId)
  const parts = data?.parts ?? []
  const entryName = view.resume.sections.flatMap((s) => s.entries).find((e) => e.entity === filter.entity)?.title

  const actionFor = (p: RankedPart) => {
    if (p.in_resume) return <span className="text-muted-foreground text-xs">In the resume</span>
    if (p.action === 'add') return (
      <Button size="xs" variant="outline" onClick={() => change.mutate(() => api<JobView>(`/jobs/${jobId}/bullets`, { json: { part_id: p.part_id, entity: p.entity } }),
        { onSuccess: () => toast.success(`Added to ${p.entry}`) })}><Plus />Add</Button>)
    if (p.action === 'summary') return (
      <Button size="xs" variant="outline" onClick={() => change.mutate(() => api<JobView>(slotPath(jobId, 'summary'), {
        method: 'PUT', json: { label: '', text: p.text, source: `part:${p.part_id}`, status: p.status } }), { onSuccess: () => toast.success('Summary replaced') })}>
        Use as summary</Button>)
    return <Button size="xs" variant="ghost" onClick={() => navigator.clipboard.writeText(p.label ? `${p.label}: ${p.text}` : p.text).then(() => toast.success('Copied'))}><Copy />Copy</Button>
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-1.5">
        {filter.keyword && <Button size="xs" variant="secondary" onClick={() => onFilter({ ...filter, keyword: undefined })}>Covers {filter.keyword}<X /></Button>}
        {filter.entity && <Button size="xs" variant="secondary" onClick={() => onFilter({ ...filter, entity: undefined })}><span className="max-w-40 truncate">For {entryName}</span><X /></Button>}
        <FacetSelect label="Status" selected={statuses} onChange={setStatuses} options={STATUSES.map((s) => ({ value: s }))} />
        <label className="text-muted-foreground flex items-center gap-1.5 text-xs"><Switch checked={onePerClaim} onCheckedChange={setOnePerClaim} className="scale-75" />one version per claim</label>
      </div>
      {filter.keyword && data?.gaps.includes(filter.keyword) && (
        <p className="bg-bad/8 rounded-md p-2.5 text-[13px]">
          Nothing in your library with an allowed status backs up <b>{filter.keyword}</b>. Try including unconfirmed sentences, or add a verified fact to your profile.
        </p>
      )}
      {data && <p className="text-muted-foreground text-xs">{parts.length} of {data.total} matching sentences, best match first.</p>}
      {parts.map((p) => (
        <PartCard key={p.part_id} label={p.label} text={p.text} status={p.status} matched={p.matched}
          meta={`${sectionLabel(p.section)}${p.entity ? ` · ${p.entity}` : ''}`} action={actionFor(p)} />
      ))}
    </div>
  )
}
