import { Pill } from '@/components/Pill'
import { statusLabel, statusTone } from '@/lib/labels'

/** A status in its colour family: verified green, needs-a-look amber, problem red, edited/AI violet. */
export function StatusBadge({ status, className }: { status: string; className?: string }) {
  return <Pill tone={statusTone(status)} className={className}>{statusLabel(status)}</Pill>
}
