import { api } from '@/api/client'
import { useJobChange } from '@/api/hooks'
import type { JobView } from '@/api/types'
import { InlineEdit } from '@/components/InlineEdit'
import { usePhone } from '@/lib/usePhone'

/** What the job is and where, each part editable in place, and the links to its posting. */
export function JobHeading({ view }: { view: JobView }) {
  const { job } = view
  const phone = usePhone()
  const change = useJobChange(job.id)
  const patch = (json: object) => change.mutate(() => api<JobView>(`/jobs/${job.id}`, { method: 'PATCH', json }))
  return (
    <div className="min-w-0">
      <InlineEdit value={job.title} required multiline={phone} placeholder="Job title" onSave={(title) => patch({ title })} className="text-xl font-semibold tracking-tight" />
      <div className="text-muted-foreground flex flex-wrap items-center gap-x-1">
        <InlineEdit value={job.company} placeholder="Company" onSave={(company) => patch({ company })} />
        <span>·</span>
        <InlineEdit value={job.location} placeholder="Location" onSave={(location) => patch({ location })} />
        {job.links.map((l) => (
          <a key={l.id} href={l.url} target="_blank" rel="noreferrer" className="text-primary ml-2 text-[13px] hover:underline">{l.host}</a>
        ))}
      </div>
    </div>
  )
}
