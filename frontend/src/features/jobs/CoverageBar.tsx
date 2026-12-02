import { percent } from '@/lib/format'

/** How many of the posting's keywords the resume covers, as a bar and a count. */
export function CoverageBar({ matched, wanted, compact }: { matched: number; wanted: number; compact?: boolean }) {
  const p = percent(matched, wanted)
  return (
    <div className="flex items-center gap-2" title={`${matched} of ${wanted} posting keywords`}>
      <div className={`bg-muted h-1.5 overflow-hidden rounded-full ${compact ? 'w-20' : 'w-32'}`}>
        <div className="bg-ok h-full rounded-full" style={{ width: `${p}%` }} />
      </div>
      <span className="text-[13px] tabular-nums">{matched}/{wanted}</span>
    </div>
  )
}
