import type { Resume, Theme } from '@/api/types'
import { ResumePaper } from './ResumePaper'

/** The top of a resume in a theme, as a small picture of its first page (153 × 198 px). */
export function ResumeThumbnail({ resume, theme }: { resume: Resume; theme: Theme }) {
  return (
    <div aria-hidden inert className="h-[198px] w-[153px] shrink-0 overflow-hidden rounded-sm border bg-white">
      <ResumePaper resume={resume} theme={theme} print
        className="origin-top-left scale-[0.1875]" style={{ width: '8.5in', minHeight: '11in' }} />
    </div>
  )
}
