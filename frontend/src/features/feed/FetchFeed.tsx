import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, RefreshCw } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useFeedFetch } from '@/api/hooks'
import type { FeedFetchStatus } from '@/api/types'
import { Button } from '@/components/ui/button'
import { plural } from '@/lib/format'
import { usePhone } from '@/lib/usePhone'

/** Fetches the followed companies' open jobs; on a phone, just the icon. */
export function FetchButton({ disabled }: { disabled: boolean }) {
  const qc = useQueryClient()
  const phone = usePhone()
  const { data: status } = useFeedFetch()
  const start = useMutation({
    mutationFn: () => api<FeedFetchStatus>('/feed/fetch', { json: {} }),
    onSuccess: (s) => qc.setQueryData(keys.feedFetch, s),
    onError: toastError,
  })
  const running = !!status?.running || start.isPending

  // When a fetch this page watched finishes, say what it brought and show the new jobs.
  const wasRunning = useRef(false)
  useEffect(() => {
    if (!status) return
    if (wasRunning.current && !status.running) {
      const r = status.result
      if (r) {
        toast.success(`${plural(r.fetched, 'open job')} fetched: ${r.added} new, ${r.updated} updated`,
          { description: r.pruned ? `${plural(r.pruned, 'closed job')} removed. ${r.total.toLocaleString()} in the pool.` : undefined })
      } else toast.error(status.error || 'Fetching failed.')
      qc.invalidateQueries({ queryKey: keys.feed })
    }
    wasRunning.current = status.running
  }, [status, qc])

  return (
    <Button variant={phone ? 'ghost' : 'default'} size={phone ? 'icon' : 'default'} disabled={disabled || running} onClick={() => start.mutate()}
      title={disabled ? 'Add companies on the Job search setup page first.' : undefined}>
      {running ? <Loader2 className="animate-spin" /> : <RefreshCw />}<span className="max-md:sr-only">{running ? 'Fetching…' : 'Fetch now'}</span>
    </Button>
  )
}

/** While a fetch runs: how far it got, and the companies being read right now. */
export function FetchProgress() {
  const { data: s } = useFeedFetch()
  if (!s?.running) return null
  const pct = s.total ? Math.round((100 * s.done) / s.total) : 0
  return (
    <div className="mb-4 space-y-1.5">
      <div role="progressbar" aria-label="Fetching jobs" aria-valuenow={pct} className="bg-muted h-1.5 overflow-hidden rounded-full">
        <div className="bg-primary h-full rounded-full transition-[width] duration-500" style={{ width: `${pct}%` }} />
      </div>
      <p className="text-muted-foreground text-[13px]">
        {s.total ? `${s.done} of ${plural(s.total, 'company', 'companies')}` : 'Starting'}
        {s.current.length > 0 && <> · reading <span className="text-foreground" dir="auto">{s.current.join(', ')}</span></>}
      </p>
    </div>
  )
}
