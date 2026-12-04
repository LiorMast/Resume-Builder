import { useMemo } from 'react'
import type { JobView } from '@/api/types'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { keywordPattern } from '@/lib/keywords'

interface Props {
  view: JobView
  label: string
  text: string
  isSummary: boolean
  onLabel: (label: string) => void
  onText: (text: string) => void
}

/** Edit the text by hand, with the posting keywords it covers. */
export function EditTextTab({ view, label, text, isSummary, onLabel, onText }: Props) {
  const aliases = useMemo(() => new Map(view.keywords.map((k) => [k.keyword, k.aliases])), [view.keywords])
  const hits = view.resume.wanted.filter((k) => keywordPattern(k, aliases.get(k)).test(`${label} ${text}`))
  const fills = hits.filter((k) => view.resume.gaps.includes(k))
  return (
    <div className="space-y-2">
      {!isSummary && <Input value={label} onChange={(e) => onLabel(e.target.value)} placeholder="Bold lead-in (optional), e.g. SQL Systems Support" aria-label="Bold lead-in" dir="auto" className="bg-card" />}
      <Textarea value={text} onChange={(e) => onText(e.target.value)} rows={isSummary ? 9 : 6} aria-label="Text" dir="auto" className="bg-card" />
      <p className="text-muted-foreground text-xs">
        Posting keywords in this text: {hits.length ? hits.join(', ') : 'none'}
        {fills.length > 0 && <span className="text-ok"> · fills a gap: {fills.join(', ')}</span>}
      </p>
    </div>
  )
}
