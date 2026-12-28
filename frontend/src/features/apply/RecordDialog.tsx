import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useFieldBank } from '@/api/hooks'
import type { MacroStep, Recording } from '@/api/types'
import { Pill } from '@/components/Pill'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { ComputerNote } from '@/features/apply/ComputerNote'
import { defaultPattern, lastClick, STEP_LABEL, targetText, valueParts } from '@/lib/apply'

const SENDS = ['click', 'dblclick', 'press']

/** Record a macro: open Playwright's recorder on a page, wait for you to close it, then review and save the steps. */
export function RecordDialog({ onClose }: { onClose: () => void }) {
  const [url, setUrl] = useState('')
  const [recId, setRecId] = useState<string | null>(null)
  const start = useMutation({
    mutationFn: () => api<{ id: string }>('/recipes/record', { json: { url: url.trim() } }),
    onSuccess: (r) => setRecId(r.id),
    onError: toastError,
  })
  const { data: rec } = useQuery({
    queryKey: ['recording', recId],
    queryFn: () => api<Recording>(`/recipes/record/${recId}`),
    enabled: recId !== null,
    refetchInterval: (q) => (q.state.data && q.state.data.status !== 'recording' ? false : 2000),
  })

  let body: React.ReactNode
  if (recId === null) {
    body = (
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); start.mutate() }}>
        <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.example.co.il/job/1234"
          aria-label="Page to start on" className="bg-card" autoFocus />
        <p className="text-muted-foreground text-xs">
          Sign in to the site first (Sign in to a site), so the recording has no password. Then apply the way you
          always do, and close the recorder window.
        </p>
        <ComputerNote />
        <DialogFooter>
          <Button type="submit" disabled={!url.trim() || start.isPending}>Start recording</Button>
        </DialogFooter>
      </form>
    )
  } else if (!rec || rec.status === 'recording') {
    body = (
      <p className="flex items-center gap-2 py-6 text-[13px]">
        <Loader2 className="size-4 animate-spin" />Recording… close the recorder window when you're done.
      </p>
    )
  } else if (rec.status === 'error') {
    body = (
      <div className="space-y-3">
        <Alert variant="destructive"><AlertDescription>{rec.error}</AlertDescription></Alert>
        <DialogFooter><Button variant="outline" onClick={() => setRecId(null)}>Try again</Button></DialogFooter>
      </div>
    )
  } else {
    body = <MacroReview recording={rec} onSaved={onClose} />
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Record a macro</DialogTitle>
          <DialogDescription>The app replays what you record on every job at that site, with your field bank's values.</DialogDescription>
        </DialogHeader>
        {body}
      </DialogContent>
    </Dialog>
  )
}

/** The recorded steps to check, values to tie to the field bank, the send step, a name and the addresses it's for. */
function MacroReview({ recording, onSaved }: { recording: Recording; onSaved: () => void }) {
  const qc = useQueryClient()
  const { data: bank } = useFieldBank()
  const recorded = recording.steps ?? []
  const [chosen, setChosen] = useState<Record<number, string>>({})  // step index → bank field key ('' = keep as typed)
  const [submit, setSubmit] = useState(() => lastClick(recorded))
  const [name, setName] = useState(() => defaultPattern(recording.url).replace(/^www\./, '').replace(/\/\*$/, ''))
  const [pattern, setPattern] = useState(() => defaultPattern(recording.url))

  const steps: MacroStep[] = recorded.map((s, i) => (chosen[i] ? { ...s, value: `{{${chosen[i]}}}` } : s))
  const fields = (bank?.fields ?? []).filter((f) => f.kind !== 'file')
  const label = (key: string) => bank?.fields.find((f) => f.key === key)?.label ?? key
  const save = useMutation({
    mutationFn: () => api('/recipes', { json: { name: name.trim(), pattern: pattern.trim(), steps, submit_step: submit } }),
    onSuccess: () => { toast.success('Macro saved'); qc.invalidateQueries({ queryKey: keys.recipes }); onSaved() },
    onError: toastError,
  })

  return (
    <div className="space-y-5 text-[13px]">
      {(recording.warnings ?? []).map((w) => <Alert key={w}><AlertDescription>{w}</AlertDescription></Alert>)}

      <section className="space-y-2">
        <h3 className="font-medium">Steps</h3>
        {steps.length === 0 ? <p className="text-muted-foreground">Nothing that can be replayed was recorded.</p> : (
          <ol className="divide-y rounded-md border">
            {steps.map((s, i) => (
              <li key={i} className="flex items-start gap-3 px-3 py-2">
                <span className="text-muted-foreground w-5 shrink-0 text-right">{i + 1}</span>
                <div className="min-w-0 flex-1 space-y-0.5" dir="auto">
                  <span className="font-medium">{STEP_LABEL[s.action]}</span>{' '}
                  {s.action === 'goto' ? <span className="break-all">{s.value}</span> : targetText(s)}
                  {s.page !== 'page' && <span className="text-muted-foreground"> (in {s.page})</span>}
                  {s.action !== 'goto' && s.action !== 'popup' && s.value && (
                    <div className="flex flex-wrap items-center gap-1">
                      {valueParts(s.value).map((p, j) => ('field' in p
                        ? <Pill key={j} tone="edit">{label(p.field)}</Pill>
                        : <span key={j} className="whitespace-pre-wrap">{p.text}</span>))}
                    </div>
                  )}
                  {i === 0 && s.action === 'goto' && <p className="text-muted-foreground text-xs">Each job's own form address is used instead.</p>}
                </div>
                {i === submit && <Pill tone="warn">Sends</Pill>}
              </li>
            ))}
          </ol>
        )}
      </section>

      {(recording.literals ?? []).length > 0 && (
        <section className="space-y-2">
          <h3 className="font-medium">Values you typed</h3>
          <p className="text-muted-foreground text-xs">Tie a value to a field bank field so each application uses yours, or keep it as typed.</p>
          {recording.literals!.map((l) => (
            <label key={l.step} className="flex items-center gap-3">
              <span className="text-muted-foreground w-14 shrink-0">Step {l.step + 1}</span>
              <span className="min-w-0 flex-1 truncate" dir="auto">“{l.value}”</span>
              <select className="bg-card h-8 rounded-md border px-2" value={chosen[l.step] ?? ''}
                onChange={(e) => setChosen((c) => ({ ...c, [l.step]: e.target.value }))}>
                <option value="">Keep as typed</option>
                {fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
              </select>
            </label>
          ))}
        </section>
      )}

      {(recording.unsupported ?? []).length > 0 && (
        <details>
          <summary className="cursor-pointer">{recording.unsupported!.length} recorded lines can't be replayed and were left out</summary>
          <pre className="bg-muted mt-2 overflow-x-auto rounded-md p-2 text-xs">{recording.unsupported!.join('\n')}</pre>
        </details>
      )}

      <section className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1">
          <span className="font-medium">The step that sends the application</span>
          <select className="bg-card block h-8 w-full rounded-md border px-2" value={submit} onChange={(e) => setSubmit(Number(e.target.value))}>
            {submit < 0 && <option value={-1}>Choose a step</option>}
            {steps.map((s, i) => SENDS.includes(s.action) && <option key={i} value={i}>{i + 1}. {STEP_LABEL[s.action]} {targetText(s)}</option>)}
          </select>
        </label>
        <label className="space-y-1">
          <span className="font-medium">Name</span>
          <Input value={name} onChange={(e) => setName(e.target.value)} className="bg-card h-8" dir="auto" />
        </label>
        <label className="space-y-1 sm:col-span-2">
          <span className="font-medium">Used for addresses like</span>
          <Input value={pattern} onChange={(e) => setPattern(e.target.value)} className="bg-card h-8 font-mono" />
          <span className="text-muted-foreground text-xs">* matches anything: www.example.co.il/jobs/* covers every job there.</span>
        </label>
      </section>

      <DialogFooter>
        <Button disabled={!steps.length || submit < 0 || !name.trim() || !pattern.trim() || save.isPending} onClick={() => save.mutate()}>
          Save macro
        </Button>
      </DialogFooter>
    </div>
  )
}
