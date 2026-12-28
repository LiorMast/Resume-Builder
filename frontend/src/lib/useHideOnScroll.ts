import { useEffect } from 'react'

const TOP = 80      // near the top the bars always show
const STEP = 8      // smaller moves are a finger resting on the screen

/** Marks <html data-bars="hidden"> while the page is scrolled down, for the `bars-hidden:` classes of the phone's bars; any
 *  scroll back up, or another page (`key`), brings them back. */
export function useHideOnScroll(key: string) {
  useEffect(() => {
    const root = document.documentElement
    let last = window.scrollY
    const show = () => { delete root.dataset.bars }
    const onScroll = () => {
      const y = window.scrollY
      if (y < TOP) show()
      else if (Math.abs(y - last) < STEP) return
      else if (y > last) root.dataset.bars = 'hidden'
      else show()
      last = y
    }
    show()
    addEventListener('scroll', onScroll, { passive: true })
    return () => { removeEventListener('scroll', onScroll); show() }
  }, [key])
}
