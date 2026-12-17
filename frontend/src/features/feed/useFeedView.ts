import { useEffect, useState } from 'react'
import type { Facets, FeedShow, FeedSort } from '@/api/types'
import { DEFAULT_FACETS } from '@/lib/feed'

const STORAGE_KEY = 'rb.feed.view'

interface Kept { facets: Facets; sort: FeedSort }
const DEFAULT_KEPT: Kept = { facets: DEFAULT_FACETS, sort: 'match' }
/** Every visit opens on the new jobs that fit the search profile. */
const DEFAULT_SHOW: FeedShow = 'new'

function load(): Kept {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Partial<Kept> | null
    return saved ? { facets: { ...DEFAULT_FACETS, ...saved.facets }, sort: saved.sort ?? DEFAULT_KEPT.sort } : DEFAULT_KEPT
  } catch {
    return DEFAULT_KEPT
  }
}

/** What the feed shows: facets and order (kept across visits), the list (new jobs that fit the profile on each visit),
 * the page, and one step of undo for changes made in one go (the search assistant, a saved filter set, Clear all).
 * Any change goes back to the first page. */
export function useFeedView() {
  const [kept, setKept] = useState<Kept>(load)
  const [show, setShowState] = useState<FeedShow>(DEFAULT_SHOW)
  const [page, setPage] = useState(0)
  const [undo, setUndo] = useState<Facets | null>(null)
  useEffect(() => localStorage.setItem(STORAGE_KEY, JSON.stringify(kept)), [kept])

  const change = (next: Partial<Kept>) => { setKept((v) => ({ ...v, ...next })); setPage(0) }
  return {
    ...kept,
    show,
    page,
    setPage,
    setShow: (s: FeedShow) => { setShowState(s); setPage(0) },
    setSort: (sort: FeedSort) => change({ sort }),
    /** `undoable`: remember the facets before, for Undo. */
    setFacets: (facets: Facets, undoable = false) => {
      if (undoable) setUndo(kept.facets)
      change({ facets })
    },
    canUndo: undo !== null,
    undo: () => { if (undo) { change({ facets: undo }); setUndo(null) } },
  }
}

export type FeedView = ReturnType<typeof useFeedView>
