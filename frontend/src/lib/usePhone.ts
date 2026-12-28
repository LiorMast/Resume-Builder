import { useSyncExternalStore } from 'react'

/** Narrower than Tailwind's `md`, so it always agrees with `max-md:` classes. */
const QUERY = '(max-width: 767.98px)'
const list = () => (typeof matchMedia === 'undefined' ? null : matchMedia(QUERY))

function subscribe(onChange: () => void) {
  const l = list()
  l?.addEventListener('change', onChange)
  return () => l?.removeEventListener('change', onChange)
}

/** Whether the phone layout is shown. For what only looks different, use `max-md:` classes instead. */
export const usePhone = () => useSyncExternalStore(subscribe, () => !!list()?.matches)
