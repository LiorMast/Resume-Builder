import { useLayoutEffect, useRef, useState } from 'react'
import type { Resume, Theme } from '@/api/types'
import { ResumePaper } from '@/components/ResumePaper'

const PAGE_WIDTH = 816  // US Letter, as the PDF: 8.5 in of 96 px

/** The resume as the PDF prints it, a full page wide, made smaller where there is less room. */
export function PagePreview({ resume, theme }: { resume: Resume; theme: Theme }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(PAGE_WIDTH)
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  return (
    <div ref={box}>
      <div className="mx-auto w-fit border" style={{ zoom: Math.min(1, width / PAGE_WIDTH) }}>
        <ResumePaper resume={resume} theme={theme} print style={{ width: PAGE_WIDTH, minHeight: '11in' }} />
      </div>
    </div>
  )
}
