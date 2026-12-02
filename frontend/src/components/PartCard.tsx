import type { Status } from '@/api/types'
import { cn } from '@/lib/utils'
import { KeywordChips } from './KeywordChips'
import { StatusBadge } from './StatusBadge'

interface Props {
  label?: string
  text: string
  status: Status
  matched?: string[]
  meta?: React.ReactNode
  action?: React.ReactNode
  className?: string
}

/** One candidate sentence: its text, the posting keywords it covers, its status, and one action. */
export function PartCard({ label, text, status, matched = [], meta, action, className }: Props) {
  return (
    <div className={cn('rounded-md border bg-card p-3', className)}>
      <p className="text-[13.5px] leading-snug" dir="auto">
        {label && <b>{label}: </b>}
        {text}
      </p>
      <div className="mt-2 flex items-end justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5">
          <StatusBadge status={status} />
          <KeywordChips keywords={matched} />
          {meta && <span className="text-muted-foreground text-xs">{meta}</span>}
        </div>
        {action}
      </div>
    </div>
  )
}
