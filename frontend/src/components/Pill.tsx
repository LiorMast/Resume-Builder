import { cn } from '@/lib/utils'

const TONES = {
  ok: 'text-ok bg-ok/10 ring-ok/25',
  warn: 'text-warn bg-warn/10 ring-warn/25',
  bad: 'text-bad bg-bad/10 ring-bad/25',
  edit: 'text-edit bg-edit/10 ring-edit/25',
  muted: 'text-muted-foreground bg-muted ring-border',
}
export type Tone = keyof typeof TONES

/** A small label in a colour family: green done, amber needs a look, red problem, violet edited, grey neutral. */
export function Pill({ tone, className, children }: { tone: Tone; className?: string; children: React.ReactNode }) {
  return (
    <span className={cn('inline-flex items-center rounded px-1.5 py-px text-xs font-medium whitespace-nowrap ring-1 ring-inset',
      TONES[tone], className)}>
      {children}
    </span>
  )
}
