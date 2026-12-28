import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Fragment } from 'react'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'

export interface Column<T> {
  header: string
  cell: (row: T) => React.ReactNode
  className?: string
}

interface Props<T> {
  rows: T[]
  columns: Column<T>[]
  rowKey: (row: T) => string | number
  onRowClick?: (row: T) => void
  selectedKey?: string | number | null
  /** A row on a phone; without it, the first column heads the row and the others follow with their headers. */
  card?: (row: T) => React.ReactNode
  empty?: React.ReactNode
  /** Server-side paging: the page shown (1-based), the page size and the total number of rows. */
  page?: { page: number; size: number; total: number; onPage: (page: number) => void }
}

const NOTHING = 'Nothing to show.'

/** What makes a row open on click and Enter. */
const opens = <T,>(row: T, onRowClick?: (row: T) => void) => onRowClick && {
  tabIndex: 0, onClick: () => onRowClick(row), onKeyDown: (e: React.KeyboardEvent) => e.key === 'Enter' && onRowClick(row),
}

/** One row's cells under each other, each with its column's header. */
export function RowDetails<T>({ row, columns, className }: { row: T; columns: Column<T>[]; className?: string }) {
  return (
    <dl className={cn('grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-1.5', className)}>
      {columns.map((c) => {
        const cell = c.cell(row)
        if (!c.header) return <dd key="" className="col-span-2 empty:hidden">{cell}</dd>
        return cell && <Fragment key={c.header}><dt className="text-muted-foreground text-xs">{c.header}</dt><dd className="min-w-0">{cell}</dd></Fragment>
      })}
    </dl>
  )
}

/** The rows as cards under each other, for a phone. */
function Cards<T>({ rows, columns, rowKey, onRowClick, selectedKey, empty, card }: Omit<Props<T>, 'page'>) {
  const [first, ...others] = columns
  const plain = (row: T) => <div className="space-y-2">{first.cell(row)}<RowDetails row={row} columns={others} /></div>
  if (!rows.length) return <p className="bg-card text-muted-foreground rounded-lg border px-4 py-8 text-center">{empty ?? NOTHING}</p>
  return (
    <ul className="bg-card divide-y rounded-lg border">
      {rows.map((row) => {
        const key = rowKey(row)
        return (
          <li key={key} {...opens(row, onRowClick)} data-state={selectedKey === key ? 'selected' : undefined}
            className={cn('data-[state=selected]:bg-muted px-3 py-2.5 outline-none', onRowClick && 'active:bg-accent focus-visible:bg-accent cursor-pointer')}>
            {(card ?? plain)(row)}
          </li>
        )
      })}
    </ul>
  )
}

/** A plain table, or cards on a phone; rows open on click (and Enter), optionally paged. */
export function DataTable<T>({ page, card, ...list }: Props<T>) {
  const { rows, columns, rowKey, onRowClick, selectedKey, empty } = list
  const phone = usePhone()
  const last = page ? Math.max(1, Math.ceil(page.total / page.size)) : 1
  return (
    <div>
      {phone ? <Cards {...list} card={card} /> : <div className="overflow-x-auto rounded-lg border bg-card">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {columns.map((c) => (
                <TableHead key={c.header} className={cn('text-muted-foreground h-9 text-xs font-medium', c.className)}>
                  {c.header}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 ? (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={columns.length} className="text-muted-foreground py-10 text-center">
                  {empty ?? NOTHING}
                </TableCell>
              </TableRow>
            ) : (
              rows.map((row) => {
                const key = rowKey(row)
                return (
                  <TableRow
                    key={key}
                    {...opens(row, onRowClick)}
                    data-state={selectedKey === key ? 'selected' : undefined}
                    className={cn(onRowClick && 'cursor-pointer focus-visible:bg-accent focus-visible:outline-none')}
                  >
                    {columns.map((c) => (
                      <TableCell key={c.header} className={cn('align-top', c.className)}>{c.cell(row)}</TableCell>
                    ))}
                  </TableRow>
                )
              })
            )}
          </TableBody>
        </Table>
      </div>}
      {page && page.total > page.size && (
        <div className="text-muted-foreground mt-2 flex items-center justify-end gap-2 text-xs">
          <span>
            {(page.page - 1) * page.size + 1}–{Math.min(page.page * page.size, page.total)} of {page.total.toLocaleString()}
          </span>
          <Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={page.page <= 1}
            onClick={() => page.onPage(page.page - 1)}><ChevronLeft /></Button>
          <Button variant="ghost" size="icon-sm" aria-label="Next page" disabled={page.page >= last}
            onClick={() => page.onPage(page.page + 1)}><ChevronRight /></Button>
        </div>
      )}
    </div>
  )
}
