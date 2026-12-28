import { Circle, CircleAlert, CircleCheck, CircleDot, CircleX } from 'lucide-react'
import { Fragment } from 'react'
import { cn } from '@/lib/utils'

export type StageState = 'todo' | 'now' | 'done' | 'needs' | 'failed'

// each state has a shape of its own, so that colour is never the only sign
const STATES = {
  todo: { Icon: Circle, word: 'not yet', color: 'text-muted-foreground' },
  now: { Icon: CircleDot, word: 'under way', color: 'text-foreground' },
  done: { Icon: CircleCheck, word: 'done', color: 'text-ok' },
  needs: { Icon: CircleAlert, word: 'needs you', color: 'text-warn' },
  failed: { Icon: CircleX, word: 'failed', color: 'text-bad' },
}

/** Where something is on its way through its stages: a symbol for each, joined by a line, read out in words. */
export function StageTrack({ stages }: { stages: { label: string; state: StageState }[] }) {
  return (
    <span className="inline-flex shrink-0 items-center">
      {stages.map(({ label, state }, i) => {
        const { Icon, word, color } = STATES[state]
        const name = `${label}: ${word}`
        return (
          <Fragment key={label}>
            {i > 0 && <span aria-hidden className="h-px w-6 bg-border" />}
            <span role="img" aria-label={name} title={name} className={cn('inline-flex', color)}>
              <Icon className="size-4" />
            </span>
          </Fragment>
        )
      })}
    </span>
  )
}

/** The stages' names once, above the tracks of a list. Each is as wide as a symbol and a line, which centres it over its
 *  symbol. Not read out: the symbols say their stage. */
export function StageNames({ labels }: { labels: string[] }) {
  return (
    <span aria-hidden className="text-muted-foreground -mx-3 inline-flex text-[11px]">
      {labels.map((label) => <span key={label} className="w-10 text-center">{label}</span>)}
    </span>
  )
}
