import { useEffect, useState } from 'react'
import type { Facets, FeedShow, FeedSort } from '@/api/types'
import { DEFAULT_FACETS } from '@/lib/feed'

const STORAGE_KEY = 'rb.feed.view'

interface View { facets: Facets; show: FeedShow; sort: FeedSort }
const DEFAULT_VIEW: View = { facets: DEFAULT_FACETS, show: 'feed', sort: 'match' }

function load(): View {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Partial<View> | null
    return saved ? { ...DEFAULT_VIEW, ...saved, facets: { ...DEFAULT_FACETS, ...saved.facets } } : DEFAULT_VIEW
  } catch {
    return DEFAULT_VIEW
  }
}

/** What the feed shows: facets, list and order (kept across visits), the page, and one step of undo for changes
 * made in one go (the search assistant, a saved filter set, Clear all). Any change goes back to the first page. */
export function useFeedView() {
  const [view, setView] = useState<View>(load)
  const [page, setPage] = useState(0)
  const [undo, setUndo] = useState<Facets | null>(null)
  useEffect(() => localStorage.setItem(STORAGE_KEY, JSON.stringify(view)), [view])

  const change = (next: Partial<View>) => { setView((v) => ({ ...v, ...next })); setPage(0) }
  return {
    ...view,
    page,
    setPage,
    setShow: (show: FeedShow) => change({ show }),
    setSort: (sort: FeedSort) => change({ sort }),
    /** `undoable`: remember the facets before, for Undo. */
    setFacets: (facets: Facets, undoable = false) => {
      if (undoable) setUndo(view.facets)
      change({ facets })
    },
    canUndo: undo !== null,
    undo: () => { if (undo) { change({ facets: undo }); setUndo(null) } },
  }
}

export type FeedView = ReturnType<typeof useFeedView>
