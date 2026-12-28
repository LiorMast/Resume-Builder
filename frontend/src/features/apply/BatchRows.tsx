import { Link } from 'react-router'
import { Pill } from '@/components/Pill'
import { StageNames, StageTrack } from '@/components/StageTrack'
import { type BatchRow, STAGES } from '@/lib/batch'
import { cn } from '@/lib/utils'

// every row has the list's columns, so that the tracks stand under each other and under their names
const ROW = 'col-span-full grid grid-cols-subgrid items-center px-3 md:px-2'

/** A batch's jobs in the order of the queue, each with its stages and state, and a link to its application. On a phone the
 *  state goes below the job. */
export function BatchRows({ rows, onPick }: { rows: BatchRow[]; onPick?: () => void }) {
  return (
    <ul className="grid grid-cols-[minmax(0,1fr)_auto_fit-content(15rem)] gap-x-3 max-md:-mr-3 max-md:-ml-1 max-md:grid-cols-[auto_minmax(0,1fr)] max-md:gap-x-5 md:text-[13px]">
      <li aria-hidden className={cn(ROW, 'bg-popover max-md:bg-background sticky -top-1.5 z-10 pt-1.5 pb-1')}>
        <span className="md:col-start-2"><StageNames labels={STAGES} /></span>
      </li>
      {rows.map((row, i) => (
        <li key={row.id} className="col-span-full grid grid-cols-subgrid">
          {row.atEnd && !rows[i - 1]?.atEnd && (
            <p className="text-muted-foreground after:bg-border col-span-full flex items-center gap-3 px-3 py-1.5 text-xs after:h-px after:flex-1 md:px-2">
              End of the queue
            </p>
          )}
          <Link to={`/applications?open=${row.id}`} onClick={onPick}
            title={`${row.title}${row.company && ` · ${row.company}`}\n${row.text}${row.time && ` · ${row.time}`}`}
            className={cn(ROW, 'hover:bg-accent rounded-md py-1.5 max-md:min-h-14 max-md:gap-y-1')}>
            <span dir="auto" className="truncate text-left max-md:col-start-2">
              <span className="font-medium">{row.title}</span>
              {row.company && <span className="text-muted-foreground"> · {row.company}</span>}
            </span>
            <span className="inline-flex max-md:col-start-1 max-md:row-span-2 max-md:row-start-1">
              <StageTrack stages={STAGES.map((label, s) => ({ label, state: row.stages[s] }))} />
            </span>
            <Pill tone={row.tone} className="max-w-full min-w-0 justify-self-start max-md:col-start-2">
              <span className="truncate">{row.text}</span>
              {row.time && <span className="shrink-0 whitespace-pre tabular-nums"> · {row.time}</span>}
            </Pill>
          </Link>
        </li>
      ))}
    </ul>
  )
}
