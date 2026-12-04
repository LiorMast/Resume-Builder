import { useMutation } from '@tanstack/react-query'
import { Loader2, Sparkles, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import { toastError } from '@/api/hooks'
import type { Facets, ParsedQuery } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { chipLabel } from '@/lib/feed'
import type { FeedView } from './useFeedView'

/** What the assistant understood, as the chips it set. */
function summary(applied: Partial<Facets>, leftover: string[]): string {
  const got = Object.entries(applied).filter(([name]) => name !== 'skills_mode')
    .flatMap(([name, v]) => (Array.isArray(v) ? v : [v]).map((x) => chipLabel(name as keyof Facets, x as string | number)))
  const note = got.length ? `Filters set: ${got.join(', ')}` : 'Nothing in that matched a filter.'
  return leftover.length ? `${note}. Not understood: ${leftover.join(', ')}` : note
}

/** Type what you want, in English or Hebrew, and the filters are set from it (rule-based, no AI). */
export function SearchAssistant({ view }: { view: FeedView }) {
  const [text, setText] = useState('')
  const [fresh, setFresh] = useState(false)
  const [note, setNote] = useState('')
  const parse = useMutation({
    mutationFn: () => api<ParsedQuery>('/feed/parse-query', { json: { text, facets: view.facets, fresh } }),
    onSuccess: (r) => {
      if (Object.keys(r.applied).length) view.setFacets(r.facets, true)
      setNote(summary(r.applied, r.leftover))
    },
    onError: toastError,
  })
  return (
    <form className="bg-card space-y-2 rounded-lg border p-3" onSubmit={(e) => { e.preventDefault(); if (text.trim()) parse.mutate() }}>
      <p className="text-[13px] font-medium">Search assistant</p>
      <Input value={text} onChange={(e) => setText(e.target.value)} dir="auto" aria-label="Describe the jobs you want"
        placeholder="junior python, Tel Aviv or remote (English or Hebrew)" />
      <div className="flex items-center justify-between gap-2">
        <label className="text-muted-foreground flex items-center gap-1.5 text-xs" title="Clear the other filters first. Otherwise only the filters your words mention change.">
          <Checkbox checked={fresh} onCheckedChange={(c) => setFresh(c === true)} />Start over
        </label>
        <Button type="submit" size="sm" disabled={!text.trim() || parse.isPending}>
          {parse.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}Apply
        </Button>
      </div>
      {note && <p className="text-muted-foreground text-xs" dir="auto">{note}</p>}
      {view.canUndo && (
        <Button type="button" size="xs" variant="ghost" onClick={() => { view.undo(); setNote('') }}><Undo2 />Undo the last change</Button>
      )}
    </form>
  )
}
