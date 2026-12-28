import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Send } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useApplySettings } from '@/api/hooks'
import type { BatchStarted } from '@/api/types'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { PhoneActionBar } from '@/components/PhoneActionBar'
import { Button } from '@/components/ui/button'
import { openBatchWindow } from '@/lib/batchWindow'
import { plural } from '@/lib/format'
import { usePhone } from '@/lib/usePhone'

const AUTOMATIC = 'The app builds a resume for each posting and sends it without showing it to you first. A job that needs you waits at the end of the queue. Keep this computer on until the batch is done.'
const REVIEW = 'Your setting is Review, so every application stops for you before it is sent. Keep this computer on until the batch is done.'

/** Stays until closed, since the names take time to read. */
function tellLeftOut(leftOut: BatchStarted['left_out']) {
  toast.warning(`${leftOut.length} left out`, {
    duration: Infinity,
    closeButton: true,
    description: (
      // `touch-pan-y`: a toast takes touches for swiping it away, which would keep a long list from scrolling.
      <ul className="max-h-[35svh] touch-pan-y space-y-1 overflow-y-auto overscroll-contain">
        {leftOut.map(({ title, company, reason }, i) => (
          <li key={i}>
            {title && <><bdi>{title}</bdi>{company && <>, <bdi>{company}</bdi></>}: </>}{reason}
          </li>
        ))}
      </ul>
    ),
  })
}

/** Sends postings as one batch. Everything that follows the answer happens even when you have left the page. */
function useSendBatch(onAnswer: () => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (postings: string[]) => api<BatchStarted>('/batches', { json: { postings } }),
    onSuccess: ({ added, left_out }) => {
      onAnswer()
      if (added > 0) openBatchWindow()
      if (left_out.length) tellLeftOut(left_out)
      for (const queryKey of [keys.applications, keys.jobs]) qc.invalidateQueries({ queryKey })
    },
    onError: toastError,
  })
}

/** How many postings are ticked, and the way to send them: at the top of the list on the PC, above the navigation on a
 *  phone. It shows nothing while none are, but stays, so that a batch under way can't be sent over. */
export function BatchBar({ ids, onClear }: { ids: string[]; onClear: () => void }) {
  const phone = usePhone()
  const { data: settings } = useApplySettings()
  const send = useSendBatch(onClear)
  const n = ids.length
  if (!n) return null

  const bar = <>
    <p className="mr-auto font-medium">{n} ticked</p>
    <Button size="sm" variant="ghost" onClick={onClear}>Clear</Button>
    <ConfirmDialog title={`Send ${plural(n, 'application')}?`} confirm={`Send ${n}`}
      description={settings?.mode === 'review' ? REVIEW : AUTOMATIC}
      trigger={<Button size="sm" disabled={send.isPending}>{send.isPending ? <Loader2 className="animate-spin" /> : <Send />}Send {n}</Button>}
      onConfirm={() => send.mutate(ids)} />
  </>
  if (phone) return <PhoneActionBar>{bar}</PhoneActionBar>
  return <div className="bg-card sticky top-0 z-20 flex items-center gap-2 rounded-lg border py-2 pr-2 pl-4 shadow-sm">{bar}</div>
}
