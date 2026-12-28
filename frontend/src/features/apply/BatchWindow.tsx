import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronUp, Minus } from 'lucide-react'
import { useEffect } from 'react'
import { api, ApiError } from '@/api/client'
import { keys, toastError, useApplications } from '@/api/hooks'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Drawer } from '@/components/ui/drawer'
import { BatchRows } from '@/features/apply/BatchRows'
import { type BatchView, batchView } from '@/lib/batch'
import { closeBatchWindow, minimizeBatchWindow, openBatchWindow, useBatchWindow } from '@/lib/batchWindow'
import { plural } from '@/lib/format'
import { usePhone } from '@/lib/usePhone'

/** Cancels applications one after the other. One that has started or ended meanwhile (409) is left as it is; what goes
 *  wrong with one doesn't keep the rest from being cancelled, and is said once. */
function useCancelAll() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (ids: number[]) => {
      const errors: unknown[] = []
      for (const id of ids) {
        try {
          await api(`/applications/${id}/cancel`, { json: {} })
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 409)) errors.push(e)
        }
      }
      if (errors.length) throw errors[0]
    },
    onError: toastError,
    onSettled: () => Promise.all([keys.applications, keys.jobs].map((queryKey) => qc.invalidateQueries({ queryKey }))),
  })
}

/** The batch in one line, which opens the rest: above the phone's navigation bar, in the corner on the PC. */
function BatchLine({ view, ...button }: { view: BatchView } & React.ComponentProps<'button'>) {
  return (
    <button type="button" data-docked {...button}
      className="bg-card hover:bg-accent bars-hidden:max-md:translate-y-(--dock) fixed right-3 bottom-3 z-30 flex h-(--dock-line) items-center gap-2 rounded-lg border px-4 text-[13px] font-medium shadow-lg transition-transform duration-200 max-md:inset-x-0 max-md:bottom-(--phone-nav) max-md:rounded-none max-md:border-x-0 max-md:border-b-0 max-md:shadow-none">
      Batch: {view.sent} of {view.rows.length} done
      {view.needsYou > 0 && ` · ${view.needsYou} ${view.needsYou === 1 ? 'needs' : 'need'} you`}
      <ChevronUp aria-hidden className="text-muted-foreground ml-auto size-4" />
    </button>
  )
}

/** Where each job of the newest batch is, over every page: a window in the corner that leaves the page usable, or a
 *  drawer on a phone, both of which minimize to one line. */
export function BatchWindow() {
  const { data } = useApplications()
  const { small, closed } = useBatchWindow()
  const phone = usePhone()
  const cancelAll = useCancelAll()
  const view = data && batchView(data)
  const again = !!view?.running && closed === view.number
  // Back for good, so that how it ends this time is seen too.
  useEffect(() => { if (again) minimizeBatchWindow() }, [again])
  if (!view || (closed === view.number && !again)) return null

  const title = `Batch · ${plural(view.rows.length, 'job')}`
  const atEnd = view.rows.filter((r) => r.atEnd).length
  const counts = `${view.sent} sent${atEnd ? ` · ${atEnd} at the end` : ''}`
  const stop = (
    <ConfirmDialog title="Stop the batch?" confirm="Stop" destructive
      description="The jobs still queued are cancelled. The one running is left to finish."
      trigger={(
        <Button size="sm" variant="outline" className="max-md:w-full" disabled={!view.queued.length || cancelAll.isPending}>Stop</Button>
      )}
      onConfirm={() => cancelAll.mutate(view.queued)} />
  )
  const close = () => closeBatchWindow(view.number)

  if (phone) {
    return (
      <Drawer open={!small} onOpenChange={(open) => (open ? openBatchWindow() : minimizeBatchWindow())}
        trigger={<BatchLine view={view} />} title={title} description={counts}
        footer={view.running ? stop : <Button variant="outline" className="w-full" onClick={close}>Close the batch</Button>}>
        <BatchRows rows={view.rows} onPick={minimizeBatchWindow} />
      </Drawer>
    )
  }
  if (small) return <BatchLine view={view} onClick={openBatchWindow} />
  return (
    <section aria-label="Batch" data-docked className="bg-popover fixed right-3 bottom-3 z-40 flex max-h-[60svh] w-[33rem] flex-col rounded-lg border shadow-xl">
      <header className="flex items-center gap-2 border-b py-2 pr-2 pl-5">
        <h2 className="font-medium">{title}</h2>
        <p className="text-muted-foreground mr-1 ml-auto text-[13px]">{counts}</p>
        {view.running ? stop : <Button size="sm" variant="outline" onClick={close}>Close</Button>}
        <Button size="icon-sm" variant="ghost" aria-label="Minimize" title="Minimize" onClick={minimizeBatchWindow}><Minus /></Button>
      </header>
      <div className="overflow-y-auto overscroll-contain p-1.5"><BatchRows rows={view.rows} /></div>
    </section>
  )
}
