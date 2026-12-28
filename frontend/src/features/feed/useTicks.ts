import { useState } from 'react'

/** The postings ticked in the feed, in the order ticked: kept while the page is open, whatever it shows. */
export function useTicks() {
  const [ids, setIds] = useState<string[]>([])
  return {
    ids,
    has: (id: string) => ids.includes(id),
    /** Ticks or unticks. `on` says which, for when it must not depend on how the posting stands. */
    toggle: (id: string, on?: boolean) => setIds((now) => {
      if ((on ?? !now.includes(id)) === now.includes(id)) return now
      return now.includes(id) ? now.filter((i) => i !== id) : [...now, id]
    }),
    clear: () => setIds([]),
  }
}
