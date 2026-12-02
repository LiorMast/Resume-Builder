import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '@/api/client'
import { useJobChange } from '@/api/hooks'
import type { JobView, Similar } from '@/api/types'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DetailDrawer } from '@/components/DetailDrawer'
import { KeywordChips } from '@/components/KeywordChips'
import { Button } from '@/components/ui/button'
import { VersionPreview } from '@/features/resumes/VersionPreview'
import { shortDate } from '@/lib/format'
import { toast } from 'sonner'

/** Resumes saved for other jobs that cover this posting's keywords; any can be the starting point here. */
export function SimilarPanel({ view }: { view: JobView }) {
  const jobId = view.job.id
  const { data = [] } = useQuery({ queryKey: ['similar', jobId, view.job.posting], queryFn: () => api<Similar[]>(`/jobs/${jobId}/similar`) })
  const [preview, setPreview] = useState<Similar | null>(null)
  const change = useJobChange(jobId)
  const startFrom = (id: number) => change.mutate(() => api<JobView>(`/jobs/${jobId}/base`, { json: { version_id: id } }),
    { onSuccess: () => { toast.success('Now editing from that resume'); setPreview(null) } })

  if (!data.length) return <p className="text-muted-foreground text-[13px]">No resume saved for another job covers these keywords yet. Once you save versions for other jobs, the closest ones show up here.</p>
  return (
    <div className="space-y-2">
      {data.map((s) => (
        <div key={s.id} className="bg-card space-y-2 rounded-md border p-3">
          <div className="flex items-start justify-between gap-2">
            <div dir="auto">
              <Link to={`/jobs/${s.job_id}`} className="font-medium hover:underline">{s.job_title}</Link>
              <p className="text-muted-foreground text-xs">{s.company} · saved {shortDate(s.saved_at)} · covers {s.matched.length} of {view.resume.wanted.length} keywords</p>
            </div>
            <Button size="xs" variant="outline" onClick={() => setPreview(s)}>Preview</Button>
          </div>
          <KeywordChips keywords={s.matched} />
        </div>
      ))}
      <DetailDrawer open={!!preview} onClose={() => setPreview(null)} wide title={preview ? `${preview.job_title}${preview.company ? ` at ${preview.company}` : ''}` : ''}>
        {preview && (
          <VersionPreview versionId={preview.id} actions={
            <ConfirmDialog
              trigger={<Button size="sm" variant="outline">Start from this</Button>}
              title="Start from this resume?"
              description="This job's resume will be this one, re-scored for this posting. Your changes to the current resume are cleared."
              confirm="Start from this resume"
              onConfirm={() => startFrom(preview.id)}
            />
          } />
        )}
      </DetailDrawer>
    </div>
  )
}
