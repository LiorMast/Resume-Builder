import { useQueryClient } from '@tanstack/react-query'
import { Undo2 } from 'lucide-react'
import { api, slotPath } from '@/api/client'
import { keys, useJobChange } from '@/api/hooks'
import type { JobView } from '@/api/types'
import { Button } from '@/components/ui/button'

/** What is different about this resume, each with the way back: it started from a saved version, parts of it were removed,
 *  or edits lost their place. */
export function JobNotices({ view }: { view: JobView }) {
  const { job } = view
  const qc = useQueryClient()
  const change = useJobChange(job.id)
  return (
    <>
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
              onClick={() => change.mutate(() => api<JobView>(`/jobs/${job.id}`, { method: 'PATCH', json: { removed: job.removed.filter((k) => k !== h.key) } }))}>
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
    </>
  )
}
