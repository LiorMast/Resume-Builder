import { X } from 'lucide-react'
import type { Facets } from '@/api/types'
import { Button } from '@/components/ui/button'
import { activeChips, clearedFacets, dropChip } from '@/lib/feed'

/** What narrows the list, one chip per value: click one to remove it. */
export function FilterChips({ facets, onChange }: { facets: Facets; onChange: (f: Facets, undoable?: boolean) => void }) {
  const chips = activeChips(facets)
  if (!chips.length) return null
  return (
    <div className="flex flex-wrap items-center gap-1.5 max-md:contents">
      {chips.map((c) => (
        <Button key={`${c.name}:${c.value}`} size="xs" variant="outline" className="bg-card" title="Remove this filter"
          onClick={() => onChange(dropChip(facets, c))}>
          <span dir="auto">{c.label}</span><X />
        </Button>
      ))}
      {chips.length > 1 && (
        <Button size="xs" variant="ghost" onClick={() => onChange(clearedFacets(facets), true)}>Clear all</Button>
      )}
    </div>
  )
}
