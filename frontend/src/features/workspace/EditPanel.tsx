import { useQuery } from '@tanstack/react-query'
import { Library, Loader2, Pencil, Sparkles, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, slotPath } from '@/api/client'
import { useJobChange } from '@/api/hooks'
import type { Candidate, JobView, SlotDetail } from '@/api/types'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { hasSlot, type Preview } from '@/lib/resume'
import { EditAiTab } from './EditAiTab'
import { EditAlternativesTab } from './EditAlternativesTab'
import { EditSaveBar, type SaveTo } from './EditSaveBar'
import { EditTextTab } from './EditTextTab'

interface Origin { source: string; status: string; label: string; text: string }

interface Props {
  view: JobView
  slot: string
  onDone: () => void
  onClose: () => void
  /** Takes the sentence off the resume; on a phone the button for it is here, not on the sheet. */
  onRemove?: () => void
  /** The text being edited, to show on the sheet before it is applied; null when the panel closes. */
  onPreview: (p: Preview | null) => void
}

// Inactive sub-tabs stay mounted (hidden) so AI results and typed text survive switching.
const tabBody = 'pt-3 data-[state=inactive]:hidden'

/** Edit one summary or bullet: AI rewrites, library alternatives or the text by hand, then where it is saved. On a
 *  phone it is in a drawer, which has the title and closes it. */
export function EditPanel({ view, slot, onDone, onClose, onRemove, onPreview }: Props) {
  const jobId = view.job.id
  const [wide, setWide] = useState(false)
  const { data: d } = useQuery({
    queryKey: ['slot', jobId, slot, wide, view.job.updated_at],
    queryFn: () => api<SlotDetail>(`${slotPath(jobId, slot)}${wide ? '?wide=1' : ''}`),
  })
  const [label, setLabel] = useState('')
  const [text, setText] = useState('')
  const [origin, setOrigin] = useState<Origin | null>(null)
  const [save, setSave] = useState<SaveTo>('resume')
  const [verified, setVerified] = useState(true)
  const change = useJobChange(jobId)

  useEffect(() => {
    if (!d) return
    setLabel(d.item.label); setText(d.item.text); setSave('resume')
    setOrigin({ source: d.item.source, status: d.item.status, label: d.item.label, text: d.item.text })
  }, [d?.item.source, d?.item.text, slot]) // eslint-disable-line react-hooks/exhaustive-deps

  const isSummary = d?.slot.kind === 'summary'
  const take = (c: Candidate) => { setLabel(c.label); setText(c.text); setOrigin({ source: c.source, status: c.status, label: c.label, text: c.text }) }
  const unchanged = origin && origin.label.trim() === label.trim() && origin.text.trim() === text.trim()
  const dirty = !!origin && !unchanged && !!text.trim()
  // What Apply sends: also used to save the preview when the resume is downloaded.
  const body = () => ({ label, text, save, verified, ...(unchanged ? { source: origin!.source, status: origin!.status } : {}) })
  const put = () => api<JobView>(slotPath(jobId, slot), { method: 'PUT', json: body() })

  useEffect(() => {
    if (origin) onPreview({ items: [{ slot, label, text }], commit: dirty ? put : undefined })
  }, [origin, label, text, save, verified]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onPreview(null), [onPreview])

  // Replacing a library sentence moves the bullet to a new slot: close the editor on the old one.
  const apply = () => change.mutate(put, { onSuccess: (v) => { onDone(); if (!hasSlot(v.resume, slot)) onClose() } })
  const revert = () => change.mutate(() => api<JobView>(slotPath(jobId, slot), { method: 'DELETE' }), { onSuccess: onDone })

  return (
    <div className="max-md:flex max-md:min-h-full max-md:flex-col" onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && text.trim()) apply() }}>
      <div className="bg-background sticky top-0 z-10 flex items-start justify-between gap-2 pb-2 max-md:hidden">
        <div className="min-w-0">
          <p className="text-muted-foreground text-xs">Editing</p>
          <p className="truncate font-medium" dir="auto">{d ? d.slot.entry || 'Professional summary' : '…'}</p>
          {d && <p className="text-muted-foreground flex items-center gap-1.5 text-xs">Now: <StatusBadge status={d.item.status} />{d.item.source}</p>}
        </div>
        <Button size="icon-sm" variant="ghost" aria-label="Close the editor" title="Close" onClick={onClose}><X /></Button>
      </div>

      {!d ? <div className="text-muted-foreground flex items-center gap-2 p-2"><Loader2 className="size-4 animate-spin" />Loading…</div> : (
        <>
          <Tabs defaultValue="ai" className="gap-0">
            <TabsList variant="line" className="w-full border-b">
              <TabsTrigger value="ai"><Sparkles />AI</TabsTrigger>
              <TabsTrigger value="alternatives"><Library />Alternatives ({d.same.length + d.other.length})</TabsTrigger>
              <TabsTrigger value="text"><Pencil />Text</TabsTrigger>
            </TabsList>
            <TabsContent value="ai" forceMount className={tabBody}>
              <EditAiTab jobId={jobId} slot={slot} label={label} text={text} isSummary={isSummary} onTake={take} />
            </TabsContent>
            <TabsContent value="alternatives" forceMount className={tabBody}>
              <EditAlternativesTab detail={d} wide={wide} onWide={setWide} isSummary={isSummary} onTake={take} />
            </TabsContent>
            <TabsContent value="text" forceMount className={tabBody}>
              <EditTextTab view={view} label={label} text={text} isSummary={isSummary} onLabel={setLabel} onText={setText} />
            </TabsContent>
          </Tabs>

          <div className="bg-background sticky bottom-0 mt-4 border-t pt-3 pb-1 max-md:-mx-4 max-md:mt-auto max-md:px-4">
            <EditSaveBar detail={d} save={save} onSave={setSave} verified={verified} onVerified={setVerified}
              canApply={!!text.trim()} pending={change.isPending} onApply={apply} onRevert={revert} onRemove={onRemove} />
          </div>
        </>
      )}
    </div>
  )
}
