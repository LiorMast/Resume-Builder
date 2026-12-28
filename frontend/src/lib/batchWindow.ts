// Whether the batch window is open, minimized or closed: each browser's own choice, remembered in localStorage.
import { useSyncExternalStore } from 'react'

interface BatchWindowState {
  /** Only its one line shows. */
  small: boolean
  /** The batch it was closed for: it stays away until that one runs again or there is a newer one. */
  closed: number | null
}
const KEY = 'rb.batch.window'
const listeners = new Set<() => void>()

function save(state: BatchWindowState) {
  localStorage.setItem(KEY, JSON.stringify(state))
  listeners.forEach((l) => l())
}

export const openBatchWindow = () => save({ small: false, closed: null })
export const minimizeBatchWindow = () => save({ small: true, closed: null })
export const closeBatchWindow = (batch: number) => save({ small: true, closed: batch })

export function useBatchWindow(): BatchWindowState {
  const saved = useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => localStorage.getItem(KEY),
  )
  return saved ? JSON.parse(saved) : { small: true, closed: null }
}
