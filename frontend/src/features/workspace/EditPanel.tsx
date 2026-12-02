import { useMutation, useQuery } from '@tanstack/react-query'
import { Loader2, Sparkles, Undo2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api, slotPath } from '@/api/client'
import { toastError, useJobChange, useSettings } from '@/api/hooks'
import type { Candidate, JobView, SlotDetail } from '@/api/types'
import { PartCard } from '@/components/PartCard'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { keywordPattern } from '@/lib/keywords'
import { PROVIDER_LABELS, PROVIDERS } from '@/lib/labels'

interface Origin { source: string; status: string; label: string; text: string }

/** Edit one summary or bullet: change the text, take an alternative or an AI rewrite, and decide where it is saved. */
export function EditPanel({ view, slot, onDone }: { view: JobView; slot: string; onDone: () => void }) {
  const jobId = view.job.id
  const [wide, setWide] = useState(false)
  const { data: d } = useQuery({
    queryKey: ['slot', jobId, slot, wide, view.job.updated_at],
    queryFn: () => api<SlotDetail>(`${slotPath(jobId, slot)}${wide ? '?wide=1' : ''}`),
  })
  const [label, setLabel] = useState('')
  const [text, setText] = useState('')
  const [origin, setOrigin] = useState<Origin | null>(null)
  const [save, setSave] = useState<'resume' | 'library' | 'replace'>('resume')
  const [verified, setVerified] = useState(true)
  const [instruction, setInstruction] = useState('')
  const { data: settings } = useSettings()
  const [provider, setProvider] = useState<string>('')
  const change = useJobChange(jobId)

  useEffect(() => {
    if (!d) return
    setLabel(d.item.label); setText(d.item.text); setSave('resume')
    setOrigin({ source: d.item.source, status: d.item.status, label: d.item.label, text: d.item.text })
  }, [d?.item.source, d?.item.text, slot]) // eslint-disable-line react-hooks/exhaustive-deps

  const isSummary = d?.slot.kind === 'summary'
  const wanted = view.resume.wanted
  const aliases = useMemo(() => new Map(view.keywords.map((k) => [k.keyword, k.aliases])), [view.keywords])
  const hits = wanted.filter((k) => keywordPattern(k, aliases.get(k)).test(`${label} ${text}`))
  const fills = hits.filter((k) => view.resume.gaps.includes(k))

  const take = (c: Candidate) => { setLabel(c.label); setText(c.text); setOrigin({ source: c.source, status: c.status, label: c.label, text: c.text }) }
  const unchanged = origin && origin.label.trim() === label.trim() && origin.text.trim() === text.trim()

  const rewrite = useMutation({
    mutationFn: () => api<{ variants: Candidate[] }>(`${slotPath(jobId, slot)}/rewrite`, { json: { label, text, instruction, provider: provider || settings?.llm_provider } }),
    onError: toastError,
  })
  const fresh = useMutation({
    mutationFn: () => api<Candidate>(`/jobs/${jobId}/summary/write`, { json: { provider: provider || settings?.llm_provider } }),
    onSuccess: take,
    onError: toastError,
  })

  const apply = () => change.mutate(() => api<JobView>(slotPath(jobId, slot), {
    method: 'PUT',
    json: { label, text, save, verified, ...(unchanged ? { source: origin!.source, status: origin!.status } : {}) },
  }), { onSuccess: onDone })

  if (!d) return <div className="text-muted-foreground flex items-center gap-2 p-2"><Loader2 className="size-4 animate-spin" />Loading…</div>

  return (
    <div className="space-y-5" onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && text.trim()) apply() }}>
      <div>
        <p className="font-medium" dir="auto">{d.slot.entry || 'Professional summary'}</p>
        <p className="text-muted-foreground flex items-center gap-1.5 text-xs">Now: <StatusBadge status={d.item.status} />{d.item.source}</p>
      </div>

      <div className="space-y-2">
        {!isSummary && <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Bold lead-in (optional), e.g. SQL Systems Support" aria-label="Bold lead-in" dir="auto" className="bg-card" />}
        <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={isSummary ? 7 : 4} aria-label="Text" dir="auto" className="bg-card" autoFocus />
        <p className="text-muted-foreground text-xs">
          Posting keywords in this text: {hits.length ? hits.join(', ') : 'none'}
          {fills.length > 0 && <span className="text-ok"> · fills a gap: {fills.join(', ')}</span>}
        </p>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-[13px] font-medium">Alternatives from your library</h3>
          <label className="text-muted-foreground flex items-center gap-1.5 text-xs"><Switch checked={wide} onCheckedChange={setWide} className="scale-75" />include unconfirmed</label>
        </div>
        {d.same.length === 0 && <p className="text-muted-foreground text-[13px]">No other sentence with an allowed status covers this {isSummary ? 'section' : 'entry'}.</p>}
        {d.same.map((c) => (
          <PartCard key={c.source} {...c} action={<Button size="xs" variant="outline" onClick={() => take(c)}>Use</Button>} />
        ))}
        {d.other.length > 0 && (
          <Collapsible>
            <CollapsibleTrigger className="text-primary text-[13px] hover:underline">From other jobs ({d.other.length}): for wording only</CollapsibleTrigger>
            <CollapsibleContent className="mt-2 space-y-2">
              <p className="text-muted-foreground text-xs">These claims belong to other employers. Borrow the phrasing, not the facts.</p>
              {d.other.map((c) => <PartCard key={c.source} {...c} meta={c.entity} action={<Button size="xs" variant="outline" onClick={() => take(c)}>Use</Button>} />)}
            </CollapsibleContent>
          </Collapsible>
        )}
      </div>

      <div className="space-y-2">
        <h3 className="text-[13px] font-medium">Rewrite with AI</h3>
        <div className="flex gap-1.5">
          <Input value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="Optional: shorter, lead with Python…" className="bg-card h-8" />
          <select aria-label="AI provider" value={provider || settings?.llm_provider || 'gemini'} onChange={(e) => setProvider(e.target.value)}
            className="bg-card h-8 rounded-md border px-1.5 text-[13px]">
            {PROVIDERS.map((p) => <option key={p} value={p}>{PROVIDER_LABELS[p]}</option>)}
          </select>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" variant="outline" className="bg-card" disabled={rewrite.isPending || !text.trim()} onClick={() => rewrite.mutate()}>
            {rewrite.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}Write 3 versions
          </Button>
          {isSummary && (
            <Button size="sm" variant="outline" className="bg-card" disabled={fresh.isPending} onClick={() => fresh.mutate()}>
              {fresh.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}Write a fresh summary
            </Button>
          )}
        </div>
        <p className="text-muted-foreground text-xs">Sends this text, the verified facts of this {isSummary ? 'profile' : 'entry'} and the posting's keyword names. Never the posting or your contact details.</p>
        {rewrite.data?.variants.map((c, i) => <PartCard key={i} {...c} action={<Button size="xs" variant="outline" onClick={() => take(c)}>Use</Button>} />)}
      </div>

      <div className="bg-card space-y-3 rounded-lg border p-3">
        <RadioGroup value={save} onValueChange={(v) => setSave(v as typeof save)} className="gap-1.5">
          <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="resume" />Use it in this resume only</label>
          <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="library" />Also save it to the library as a new sentence</label>
          <label className={`flex items-start gap-2 text-[13px] ${d.target ? '' : 'opacity-50'}`}>
            <RadioGroupItem value="replace" disabled={!d.target} className="mt-0.5" />
            <span>
              Replace the original {d.target?.kind === 'fact' ? 'profile fact' : 'library sentence'}
              {d.target ? <span className="text-muted-foreground block text-xs" dir="auto">{d.target.text.slice(0, 110)}{d.target.text.length > 110 && '…'}</span>
                : <span className="text-muted-foreground block text-xs">This text didn't come from the library or the profile.</span>}
            </span>
          </label>
        </RadioGroup>
        {(save === 'library' || (save === 'replace' && d.target?.kind === 'part')) && (
          <label className="flex items-center gap-2 text-[13px]"><Switch checked={verified} onCheckedChange={setVerified} />Mark it verified (I vouch for it)</label>
        )}
        <div className="flex items-center gap-2">
          <Button onClick={apply} disabled={!text.trim() || change.isPending}>{change.isPending && <Loader2 className="animate-spin" />}Apply</Button>
          <span className="text-muted-foreground text-xs">Ctrl+Enter</span>
          {d.edited && (
            <Button variant="ghost" className="ml-auto" onClick={() => change.mutate(() => api<JobView>(slotPath(jobId, slot), { method: 'DELETE' }), { onSuccess: onDone })}>
              <Undo2 />Back to the generated text
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}
