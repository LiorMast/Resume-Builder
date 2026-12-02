import { cn } from '@/lib/utils'
import { statusLabel, statusTone } from '@/lib/labels'

const TONES = {
  ok: 'text-ok bg-ok/10 ring-ok/25',
  warn: 'text-warn bg-warn/10 ring-warn/25',
  bad: 'text-bad bg-bad/10 ring-bad/25',
  edit: 'text-edit bg-edit/10 ring-edit/25',
}

/** A status in its colour family: verified green, needs-a-look amber, problem red, edited/AI violet. */
export function StatusBadge({ status, className }: { status: string; className?: string }) {
  return (
    <span className={cn('inline-flex items-center rounded px-1.5 py-px text-xs font-medium ring-1 ring-inset',
      TONES[statusTone(status)], className)}>
      {statusLabel(status)}
    </span>
  )
}
