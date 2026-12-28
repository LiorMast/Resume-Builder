import { SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import type { FeedSearch } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Drawer } from '@/components/ui/drawer'
import { activeChips, clearedFacets } from '@/lib/feed'
import { plural } from '@/lib/format'
import { FilterPanel } from './FilterPanel'
import type { FeedView } from './useFeedView'

/** The filter panel on a phone: an icon with the number of filters set, which opens the panel in a drawer. */
export function FilterDrawer({ view, answer }: { view: FeedView; answer?: FeedSearch }) {
  const [open, setOpen] = useState(false)
  const n = activeChips(view.facets).length
  return (
    <Drawer open={open} onOpenChange={setOpen} title="Filters"
      trigger={
        <Button variant="ghost" size="icon" className="relative" aria-label={n ? `Filters, ${n} set` : 'Filters'}>
          <SlidersHorizontal />
          {n > 0 && <span className="bg-primary text-primary-foreground absolute top-0.5 right-0.5 min-w-4 rounded-full px-1 text-[10px] leading-4 font-semibold">{n}</span>}
        </Button>
      }
      footer={
        <div className="flex gap-2">
          {n > 0 && <Button variant="ghost" onClick={() => view.setFacets(clearedFacets(view.facets), true)}>Clear all</Button>}
          <Button className="flex-1" onClick={() => setOpen(false)}>Show {answer ? plural(answer.total, 'job') : 'the jobs'}</Button>
        </div>
      }>
      <FilterPanel view={view} answer={answer} />
    </Drawer>
  )
}
