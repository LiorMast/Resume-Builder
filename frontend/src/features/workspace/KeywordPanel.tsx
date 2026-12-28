import { Scissors } from 'lucide-react'
import type { Resume } from '@/api/types'
import { KeywordChips } from '@/components/KeywordChips'
import { Button } from '@/components/ui/button'
import { CoverageBar } from '@/features/jobs/CoverageBar'
import { PageMeter } from '@/features/jobs/PageMeter'

interface Props {
  resume: Resume
  pages: number | null
  goal: number
  /** How many sentences show their short version. */
  shortened: number
  onShorten: () => void
  /** The keyword marked on the sheet. */
  active: string | null
  /** Hovering a covered keyword (null when it ends), and pressing one. */
  onHover?: (keyword: string | null) => void
  onPick?: (keyword: string) => void
  /** Pressing one the resume lacks. */
  onGap: (keyword: string) => void
}

/** How well the resume fits the posting: the keywords it covers and lacks, and its length against the goal. */
export function KeywordPanel({ resume, pages, goal, shortened, onShorten, active, onHover, onPick, onGap }: Props) {
  return (
    <div className="flex flex-wrap items-start gap-x-6 gap-y-2 max-md:gap-y-4">
      <div className="space-y-1.5 pt-0.5">
        <CoverageBar matched={resume.matched.length} wanted={resume.wanted.length} />
        <div className="flex items-center gap-1">
          <PageMeter pages={pages} goal={goal} shortened={shortened} />
          <Button size="xs" variant="ghost" onClick={onShorten}><Scissors />Shorten</Button>
        </div>
      </div>
      <div className="min-w-0 flex-1 space-y-1.5 max-md:basis-full max-md:space-y-3">
        <KeywordChips keywords={resume.matched} tone="matched" active={active} onHover={onHover} onClick={onPick} />
        {resume.gaps.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground text-xs">Not in the resume yet:</span>
            <KeywordChips keywords={resume.gaps} tone="gap" onClick={onGap} />
          </div>
        )}
        {!resume.wanted.length && <p className="text-muted-foreground text-[13px]">No dictionary keywords found in the posting. Check it under Posting.</p>}
      </div>
    </div>
  )
}
