import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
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
  empty?: React.ReactNode
  /** Server-side paging: the page shown (1-based), the page size and the total number of rows. */
  page?: { page: number; size: number; total: number; onPage: (page: number) => void }
}

/** A plain table; rows open on click (and Enter), optionally paged. */
export function DataTable<T>({ rows, columns, rowKey, onRowClick, selectedKey, empty, page }: Props<T>) {
  const last = page ? Math.max(1, Math.ceil(page.total / page.size)) : 1
  return (
    <div>
      <div className="overflow-x-auto rounded-lg border bg-card">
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
                  {empty ?? 'Nothing to show.'}
                </TableCell>
              </TableRow>
            ) : (
              rows.map((row) => {
                const key = rowKey(row)
                return (
                  <TableRow
                    key={key}
                    tabIndex={onRowClick ? 0 : undefined}
                    onClick={onRowClick && (() => onRowClick(row))}
                    onKeyDown={onRowClick && ((e) => e.key === 'Enter' && onRowClick(row))}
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
      </div>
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
