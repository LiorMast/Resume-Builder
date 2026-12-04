import { useMutation } from '@tanstack/react-query'
import { Loader2, Scissors } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { toastError, useJobChange, useSettings } from '@/api/hooks'
import type { JobView, ShortenItem } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import type { Preview } from '@/lib/resume'
import { ProviderSelect } from './ProviderSelect'

const words = (s: string) => s.split(/\s+/).filter(Boolean).length
const dropped = (i: ShortenItem) => i.matched_before.filter((k) => !i.matched_after.includes(k))

/** Shorten the summary and every bullet with AI, see the kept ones on the sheet, then apply them. */
export function ShortenPanel({ view, onPreview }: { view: JobView; onPreview: (p: Preview | null) => void }) {
  const jobId = view.job.id
  const { data: settings } = useSettings()
  const [provider, setProvider] = useState('')
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const change = useJobChange(jobId)
  const write = useMutation({
    mutationFn: () => api<{ items: ShortenItem[]; failed: number }>(`/jobs/${jobId}/shorten`, { json: { provider: provider || settings?.llm_provider } }),
    // Versions that lose a posting keyword start unticked.
    onSuccess: (r) => setPicked(new Set(r.items.filter((i) => !dropped(i).length).map((i) => i.slot))),
    onError: toastError,
  })
  const items = write.data?.items ?? []
  const chosen = items.filter((i) => picked.has(i.slot)).map((i) => ({ slot: i.slot, label: '', text: i.after }))
  const save = () => api<JobView>(`/jobs/${jobId}/edits`, { json: { items: chosen } })

  useEffect(() => {
    onPreview(chosen.length ? { items: chosen, commit: save } : null)
  }, [write.data, picked]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onPreview(null), [onPreview])

  const toggle = (slot: string, on: boolean) => setPicked((p) => { const n = new Set(p); if (on) n.add(slot); else n.delete(slot); return n })
  const apply = () => change.mutate(save, {
    onSuccess: () => { toast.success(`Applied ${chosen.length} shorter version${chosen.length === 1 ? '' : 's'}`); write.reset(); setPicked(new Set()) },
  })

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <p className="text-muted-foreground text-[13px]">
          Writes a shorter version of the summary and of every bullet, from the same verified facts.
          The ticked ones show on the resume before you apply them.
        </p>
        <div className="flex gap-1.5">
          <Button size="sm" variant="outline" className="bg-card" disabled={write.isPending} onClick={() => write.mutate()}>
            {write.isPending ? <Loader2 className="animate-spin" /> : <Scissors />}{items.length ? 'Write again' : 'Write shorter versions'}
          </Button>
          <ProviderSelect value={provider} onChange={setProvider} />
        </div>
      </div>

      {write.data && (
        <>
          <p className="text-muted-foreground text-xs">
            {items.length ? `${items.length} shorter version${items.length === 1 ? '' : 's'}` : 'Nothing came back shorter.'}
            {write.data.failed > 0 && ` · ${write.data.failed} could not be written`}
          </p>
          <ul className="space-y-2">
            {items.map((i) => {
              const lost = dropped(i)
              return (
                <li key={i.slot}>
                  <label className="bg-card flex gap-2.5 rounded-md border p-3">
                    <Checkbox checked={picked.has(i.slot)} onCheckedChange={(c) => toggle(i.slot, c === true)} className="mt-0.5" />
                    <span className="min-w-0 space-y-1">
                      <span className="text-muted-foreground block text-xs" dir="auto">{i.entry || 'Professional summary'}</span>
                      <span className="block text-[13.5px] leading-snug" dir="auto">{i.after}</span>
                      <span className="text-muted-foreground block text-xs">
                        {words(i.before)} → {words(i.after)} words
                        {lost.length > 0 && <span className="text-warn"> · drops {lost.join(', ')}</span>}
                      </span>
                    </span>
                  </label>
                </li>
              )
            })}
          </ul>
          {items.length > 0 && (
            <Button onClick={apply} disabled={!chosen.length || change.isPending}>
              {change.isPending && <Loader2 className="animate-spin" />}Apply {chosen.length} selected
            </Button>
          )}
        </>
      )}
    </div>
  )
}
