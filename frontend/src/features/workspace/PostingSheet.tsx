import { useMutation } from '@tanstack/react-query'
import { FileText, RotateCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import { toastError, useJobChange } from '@/api/hooks'
import type { JobView, PostingRead } from '@/api/types'
import { DetailDrawer } from '@/components/DetailDrawer'
import { PasteDropzone } from '@/components/PasteDropzone'
import { Button } from '@/components/ui/button'
import { readScreenshot } from '@/features/jobs/posting'
import { usePhone } from '@/lib/usePhone'

/** The posting text, editable; saving re-reads its keywords. */
export function PostingSheet({ view }: { view: JobView }) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState(view.job.posting)
  useEffect(() => setText(view.job.posting), [view.job.posting, open])
  const change = useJobChange(view.job.id)
  const phone = usePhone()
  const link = view.job.links[0]?.url
  const refetch = useMutation({
    mutationFn: () => api<PostingRead>('/postings/fetch', { json: { url: link } }),
    onSuccess: (r) => (r.text ? setText(r.text) : toastError(new Error(r.error ?? 'The page had no posting text.'))),
    onError: toastError,
  })
  const actions = (
    <div className="flex justify-between gap-2">
      {link ? <Button variant="ghost" disabled={refetch.isPending} onClick={() => refetch.mutate()}><RotateCw />Read it again<span className="max-md:sr-only"> from the link</span></Button> : <span />}
      <Button disabled={text === view.job.posting || change.isPending}
        onClick={() => change.mutate(() => api<JobView>(`/jobs/${view.job.id}`, { method: 'PATCH', json: { posting: text } }), { onSuccess: () => setOpen(false) })}>
        Save posting
      </Button>
    </div>
  )
  return (
    <>
      <Button variant="outline" size="sm" className="bg-card" onClick={() => setOpen(true)}><FileText />Posting</Button>
      <DetailDrawer open={open} onClose={() => setOpen(false)} title="The posting" wide
        description="The resume is tailored to the keywords in this text. Edit it if the page had more or less than the job itself."
        footer={phone && actions}>
        <div className="space-y-3">
          <PasteDropzone value={text} onChange={setText} readImage={readScreenshot} rows={22} placeholder="Paste the posting here" />
          {!phone && actions}
        </div>
      </DetailDrawer>
    </>
  )
}
