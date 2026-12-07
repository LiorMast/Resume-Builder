import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Resume } from '@/api/types'
import { ResumePaper } from '@/components/ResumePaper'
import { type PreviewItem, withPreview } from '@/lib/resume'

// The text area of a page of the downloaded file: US Letter less to_docx's margins (0.7in sides, 0.6in top and bottom).
const TEXT_WIDTH = '7.1in'
const PAGE_BODY_PX = 9.8 * 96

/** How long a laid-out resume will print, in pages to one decimal. */
function measure(paper: HTMLElement) {
  const css = getComputedStyle(paper)
  const height = paper.clientHeight - parseFloat(css.paddingTop) - parseFloat(css.paddingBottom)
  return Math.max(0.1, Math.round((height / PAGE_BODY_PX) * 10) / 10)
}

/**
 * The resume fitted to `limit` pages: while it runs longer, the next short version from the bottom (`shorts` are in
 * resume order) takes its sentence's place. Measured on a hidden copy laid out like the file: render `measurer`.
 * `used` names the slots showing their short version, for saving and downloading the same resume.
 */
export function useFit(resume: Resume, shorts: PreviewItem[], limit: number) {
  const ref = useRef<HTMLDivElement>(null)
  const [fit, setFit] = useState({ n: 0, pages: null as number | null })
  // Start over from the full sentences whenever the resume, its short versions or the limit change.
  const [inputs, setInputs] = useState({ resume, shorts, limit })
  if (inputs.resume !== resume || inputs.shorts !== shorts || inputs.limit !== limit) {
    setInputs({ resume, shorts, limit })
    setFit({ n: 0, pages: null })
  }
  const used = useMemo(() => shorts.slice(shorts.length - fit.n), [shorts, fit.n])
  const fitted = useMemo(() => (used.length ? withPreview(resume, used) : resume), [resume, used])

  useLayoutEffect(() => {
    const paper = ref.current?.firstElementChild as HTMLElement | null
    if (!paper) return
    const step = () => {
      const pages = measure(paper)
      setFit((f) => (pages > limit && f.n < shorts.length ? { n: f.n + 1, pages }
        : f.pages === pages ? f : { ...f, pages }))
    }
    step()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(step)  // late font loads change the layout
    observer.observe(paper)
    return () => observer.disconnect()
  }, [fitted, limit, shorts.length])

  const measurer = (
    <div ref={ref} aria-hidden className="pointer-events-none invisible fixed top-0 -left-[10000px]">
      <ResumePaper resume={fitted} print className="box-content" style={{ width: TEXT_WIDTH }} />
    </div>
  )
  return { resume: fitted, used: used.map((s) => s.slot), pages: fit.pages, measurer }
}

/** The resume's estimated length against the page goal, as a bar and "≈1.4 / 1.5 pages". */
export function PageMeter({ pages, goal, shortened }: { pages: number | null; goal: number; shortened: number }) {
  const over = pages !== null && pages > goal
  return (
    <div className="flex items-center gap-2" title="Estimated from the layout of the downloaded file">
      <div className="bg-muted h-1.5 w-20 overflow-hidden rounded-full">
        <div className={`h-full rounded-full ${over ? 'bg-warn' : 'bg-ok'}`} style={{ width: `${pages === null ? 0 : Math.min(100, (pages / goal) * 100)}%` }} />
      </div>
      <span className={`text-[13px] tabular-nums ${over ? 'text-warn' : ''}`}>≈{pages ?? '…'} / {goal} pages</span>
      {shortened > 0 && <span className="text-muted-foreground text-xs">· {shortened} shortened</span>}
    </div>
  )
}
