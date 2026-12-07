import { useMutation } from '@tanstack/react-query'
import { Loader2, Scissors, Unlink } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { toastError, useJobChange, useSettings } from '@/api/hooks'
import type { JobView, ShortenItem } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { InlineEdit } from '@/components/InlineEdit'
import { keywordPattern } from '@/lib/keywords'
import { ProviderSelect } from './ProviderSelect'

const words = (s: string) => s.split(/\s+/).filter(Boolean).length

/**
 * Shorten the summary and every bullet with AI and link the chosen versions to their sentences. A linked version is
 * used only while the resume runs past its length limit, from the bottom up, and lapses once its sentence changes.
 */
export function ShortenPanel({ view }: { view: JobView }) {
  const jobId = view.job.id
  const { data: settings } = useSettings()
  const [provider, setProvider] = useState('')
  const [picked, setPicked] = useState<Set<string>>(new Set())
  // Hand edits of the written versions, by slot, before they are linked.
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const change = useJobChange(jobId)
  const write = useMutation({
    mutationFn: () => api<{ items: ShortenItem[]; failed: number }>(`/jobs/${jobId}/shorten`, { json: { provider: provider || settings?.llm_provider } }),
    // Versions that lose a posting keyword start unticked.
    onSuccess: (r) => { setDrafts({}); setPicked(new Set(r.items.filter((i) => !dropped(i, i.after).length).map((i) => i.slot))) },
    onError: toastError,
  })
  const items = write.data?.items ?? []
  const aliases = new Map(view.keywords.map((k) => [k.keyword, k.aliases]))
  // The posting keywords the full sentence has and `text` lost (checked again after a hand edit).
  const dropped = (i: ShortenItem, text: string) => text === i.after
    ? i.matched_before.filter((k) => !i.matched_after.includes(k))
    : i.matched_before.filter((k) => !keywordPattern(k, aliases.get(k)).test(text))
  const textOf = (i: ShortenItem) => drafts[i.slot] ?? i.after
  const chosen = items.filter((i) => picked.has(i.slot)).map((i) => ({ slot: i.slot, text: textOf(i) }))
  const limit = view.options.shorten_over
  const linked = new Map(view.shorts.map((s) => [s.slot, s.text]))
  const entryOf = new Map(items.map((i) => [i.slot, i.entry]))

  const toggle = (slot: string, on: boolean) => setPicked((p) => { const n = new Set(p); if (on) n.add(slot); else n.delete(slot); return n })
  const apply = () => change.mutate(() => api<JobView>(`/jobs/${jobId}/shorts`, { json: { items: chosen } }), {
    onSuccess: () => { toast.success(`Linked ${chosen.length} short version${chosen.length === 1 ? '' : 's'}`); write.reset(); setPicked(new Set()) },
  })
  const relink = (slot: string, text: string) => change.mutate(() => api<JobView>(`/jobs/${jobId}/shorts`, { json: { items: [{ slot, text }] } }))
  const unlink = (slot: string) => change.mutate(() => api<JobView>(`/jobs/${jobId}/shorts/${encodeURIComponent(slot)}`, { method: 'DELETE' }))

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <p className="text-muted-foreground text-[13px]">
          Writes a shorter version of the summary and of every bullet, from the same verified facts.
          Click a version to edit it. Linked versions stay in reserve: when the resume runs past {limit} pages they replace their sentences
          from the bottom up, only as many as it takes to fit. Change the limit under Options or in Settings.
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
              const text = textOf(i)
              const lost = dropped(i, text)
              return (
                <li key={i.slot}>
                  <div className="bg-card flex gap-2.5 rounded-md border p-3">
                    <Checkbox checked={picked.has(i.slot)} onCheckedChange={(c) => toggle(i.slot, c === true)} className="mt-0.5"
                      aria-label={`Link the short version for ${i.entry || 'the summary'}`} />
                    <span className="min-w-0 space-y-1">
                      <span className="text-muted-foreground block text-xs" dir="auto">
                        {i.entry || 'Professional summary'}{linked.has(i.slot) && ' · replaces the linked short version'}
                      </span>
                      <InlineEdit multiline required value={text} placeholder="Short version" className="text-[13.5px] leading-snug"
                        onSave={(v) => setDrafts((d) => ({ ...d, [i.slot]: v }))} />
                      <span className="text-muted-foreground block text-xs">
                        {words(i.before)} → {words(text)} words
                        {lost.length > 0 && <span className="text-warn"> · drops {lost.join(', ')}</span>}
                      </span>
                    </span>
                  </div>
                </li>
              )
            })}
          </ul>
          {items.length > 0 && (
            <Button onClick={apply} disabled={!chosen.length || change.isPending}>
              {change.isPending && <Loader2 className="animate-spin" />}Link {chosen.length} selected
            </Button>
          )}
        </>
      )}

      {view.shorts.length > 0 && (
        <div className="space-y-2">
          <p className="text-[13px] font-medium">Linked short versions ({view.shorts.length})</p>
          <ul className="space-y-1.5">
            {view.shorts.map((s) => (
              <li key={s.slot} className="bg-card flex items-start gap-2 rounded-md border p-2.5">
                <span className="min-w-0 flex-1 space-y-0.5">
                  {entryOf.has(s.slot) && <span className="text-muted-foreground block text-xs" dir="auto">{entryOf.get(s.slot) || 'Professional summary'}</span>}
                  <InlineEdit multiline required value={s.text} placeholder="Short version" className="text-[13px] leading-snug"
                    onSave={(v) => relink(s.slot, v)} />
                </span>
                <Button size="xs" variant="ghost" title="Unlink: always use the full sentence" disabled={change.isPending} onClick={() => unlink(s.slot)}>
                  <Unlink />
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
