import { useLayoutEffect, useRef, useState } from 'react'
import type { Resume } from '@/api/types'
import { ResumePaper } from '@/components/ResumePaper'

// The text area of a page of the downloaded file: US Letter less to_docx's margins (0.7in sides, 0.6in top and bottom).
const TEXT_WIDTH = '7.1in'
const PAGE_BODY_PX = 9.8 * 96

/** How long the resume will print, in pages to one decimal: measured on a hidden copy laid out like the file. */
function usePageCount() {
  const ref = useRef<HTMLDivElement>(null)
  const [pages, setPages] = useState<number | null>(null)
  useLayoutEffect(() => {
    const paper = ref.current?.firstElementChild as HTMLElement | null
    if (!paper || typeof ResizeObserver === 'undefined') return
    const measure = () => {
      const css = getComputedStyle(paper)
      const height = paper.clientHeight - parseFloat(css.paddingTop) - parseFloat(css.paddingBottom)
      setPages(Math.max(0.1, Math.round((height / PAGE_BODY_PX) * 10) / 10))
    }
    const observer = new ResizeObserver(measure)
    observer.observe(paper)
    return () => observer.disconnect()
  }, [])
  return { ref, pages }
}

/** The resume's estimated length against the page goal, as a bar and "≈1.4 / 1.5 pages". */
export function PageMeter({ resume, goal }: { resume: Resume; goal: number }) {
  const { ref, pages } = usePageCount()
  const over = pages !== null && pages > goal
  return (
    <>
      <div ref={ref} aria-hidden className="pointer-events-none invisible fixed top-0 -left-[10000px]">
        <ResumePaper resume={resume} print className="box-content" style={{ width: TEXT_WIDTH }} />
      </div>
      <div className="flex items-center gap-2" title="Estimated from the layout of the downloaded file">
        <div className="bg-muted h-1.5 w-20 overflow-hidden rounded-full">
          <div className={`h-full rounded-full ${over ? 'bg-warn' : 'bg-ok'}`} style={{ width: `${pages === null ? 0 : Math.min(100, (pages / goal) * 100)}%` }} />
        </div>
        <span className={`text-[13px] tabular-nums ${over ? 'text-warn' : ''}`}>≈{pages ?? '…'} / {goal} pages</span>
      </div>
    </>
  )
}
