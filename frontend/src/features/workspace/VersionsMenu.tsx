import { useQueryClient } from '@tanstack/react-query'
import { History } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import { keys, toastError, useJobChange, useVersions } from '@/api/hooks'
import type { JobView } from '@/api/types'
import { DetailDrawer } from '@/components/DetailDrawer'
import { Button } from '@/components/ui/button'
import { VersionPreview } from '@/features/resumes/VersionPreview'
import { dateTime } from '@/lib/format'
import { toast } from 'sonner'

/** This job's saved versions: view, mark as sent, start from, delete. */
export function VersionsMenu({ view }: { view: JobView }) {
  const jobId = view.job.id
  const { data: versions = [] } = useVersions(jobId)
  const [open, setOpen] = useState<number | null>(null)
  const change = useJobChange(jobId)
  const qc = useQueryClient()
  const sentId = view.job.sent_version_id

  const act = (call: () => Promise<JobView>, done: string) =>
    change.mutate(call, { onSuccess: () => { toast.success(done); setOpen(null) } })

  return (
    <>
      <Button variant="outline" size="sm" className="bg-card" onClick={() => setOpen(versions[0]?.id ?? -1)} disabled={!versions.length}>
        <History />Versions{versions.length > 0 && ` (${versions.length})`}
      </Button>
      <DetailDrawer open={open !== null} onClose={() => setOpen(null)} title="Saved versions" wide
        description="Each download or save keeps a copy of the resume as it was.">
        <div className="mb-4 flex flex-wrap gap-1.5">
          {versions.map((v) => (
            <Button key={v.id} size="sm" variant={open === v.id ? 'secondary' : 'ghost'} onClick={() => setOpen(v.id)}>
              {dateTime(v.saved_at)}{v.id === sentId && <span className="text-ok">· sent</span>}
            </Button>
          ))}
        </div>
        {open !== null && open > 0 && (
          <VersionPreview versionId={open} actions={<>
            <Button size="sm" variant="outline" disabled={open === sentId}
              onClick={() => act(() => api<JobView>(`/jobs/${jobId}/sent`, { method: 'PUT', json: { version_id: open } }), 'Marked as the version you sent')}>
              {open === sentId ? 'The version you sent' : 'Mark as sent'}
            </Button>
            <Button size="sm" variant="outline"
              onClick={() => act(() => api<JobView>(`/jobs/${jobId}/base`, { json: { version_id: open } }), 'Now editing from this version')}>
              Edit from this version
            </Button>
            <Button size="sm" variant="ghost" className="text-bad"
              onClick={() => api(`/versions/${open}`, { method: 'DELETE' }).then(() => {
                toast.success('Version deleted'); setOpen(null)
                qc.invalidateQueries({ queryKey: keys.versions }); qc.invalidateQueries({ queryKey: keys.job(jobId) })
              }, toastError)}>
              Delete
            </Button>
          </>} />
        )}
      </DetailDrawer>
    </>
  )
}
