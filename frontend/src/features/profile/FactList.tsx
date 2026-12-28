import { CircleCheck, CircleHelp, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { InlineEdit } from '@/components/InlineEdit'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import type { Obj } from '@/lib/profile'
import { withFacts } from '@/lib/profileSections'
import { cn } from '@/lib/utils'

/** A fact's status as a toggle: verified facts go on resumes as written, unconfirmed ones don't. */
export function FactStatus({ status, onChange }: { status: string; onChange: (status: string) => void }) {
  const verified = status === 'verified'
  return (
    <button type="button" onClick={() => onChange(verified ? 'unconfirmed' : 'verified')}
      title={verified ? 'Verified: can go on resumes as written. Click to mark unconfirmed.' : 'Unconfirmed: kept off resumes as written. Click to mark verified.'}
      aria-label={verified ? 'Verified, click to mark unconfirmed' : 'Unconfirmed, click to mark verified'}
      className={cn('mt-0.5 grid size-6 shrink-0 place-items-center rounded-full focus-visible:outline-2 max-md:size-10',
        verified ? 'text-ok hover:bg-ok/15' : 'text-warn hover:bg-warn/25 md:bg-warn/15')}>
      {verified ? <CircleCheck className="size-4" /> : <CircleHelp className="size-4" />}
    </button>
  )
}

interface Props {
  entityId: string
  facts: Obj[]
  /** `undo` names a removal, so it can be undone. */
  onChange: (facts: Obj[], undo?: string) => void
}

/** An entry's facts: click the text to edit it, the mark to switch its status; the box at the end adds facts, one per line. */
export function FactList({ entityId, facts, onChange }: Props) {
  const [draft, setDraft] = useState('')
  const set = (i: number, patch: Obj) => onChange(facts.map((f, j) => (j === i ? { ...f, ...patch } : f)))
  const add = () => {
    const next = withFacts(entityId, facts, draft.split('\n').map((text) => ({ text, status: 'verified' })))
    if (next.length > facts.length) onChange(next)
    setDraft('')
  }
  return (
    <div className="space-y-1">
      <ul className="divide-y">
        {facts.map((f, i) => (
          <li key={String(f.id)} className="group flex items-start gap-2 py-1.5 max-md:-mx-2 max-md:gap-1 max-md:py-0">
            <FactStatus status={String(f.status)} onChange={(status) => set(i, { status })} />
            <InlineEdit multiline required value={String(f.text ?? '')} placeholder="A fact" onSave={(text) => set(i, { text })} className="flex-1 py-0.5 leading-relaxed" />
            <Button variant="ghost" size="icon-xs" aria-label="Delete this fact" className="mt-0.5 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 max-md:mt-1.5 max-md:opacity-50 pointer-coarse:opacity-100"
              onClick={() => onChange(facts.filter((_, j) => j !== i), 'Fact deleted')}><Trash2 /></Button>
          </li>
        ))}
      </ul>
      <Textarea value={draft} rows={Math.min(6, draft.split('\n').length)} dir="auto" aria-label="Add a fact"
        placeholder={facts.length ? 'Add a fact, then press Enter (paste several lines to add several)' : 'Add the first fact, then press Enter'}
        className="bg-card min-h-0 resize-none border-dashed py-1.5 focus:border-solid"
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); add() }
          if (e.key === 'Escape') setDraft('')
        }} />
    </div>
  )
}
