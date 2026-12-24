import { useEffect } from 'react'
import { useBeforeUnload, useBlocker } from 'react-router'

/** Ask before another page, or closing the tab, drops changes. `isUnsaved` is read when leaving, not before. */
export function useUnsavedGuard(isUnsaved: () => boolean) {
  const blocker = useBlocker(({ currentLocation, nextLocation }) => isUnsaved() && currentLocation.pathname !== nextLocation.pathname)
  useEffect(() => {
    if (blocker.state !== 'blocked') return
    if (window.confirm('Leave without saving your changes?')) blocker.proceed()
    else blocker.reset()
  }, [blocker])
  useBeforeUnload((e) => { if (isUnsaved()) e.preventDefault() })
}
