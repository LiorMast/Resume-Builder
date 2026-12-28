import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Loader2, Plus, Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { FeedCompanies, FeedCompany } from '@/api/types'
import { type Column, DataTable, RowDetails } from '@/components/DataTable'
import { DetailDrawer } from '@/components/DetailDrawer'
import { Pill } from '@/components/Pill'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { BOARD_PLACEHOLDERS, SOURCE_LABELS } from '@/lib/labels'
import { usePhone } from '@/lib/usePhone'

const BLANK: FeedCompany = { company: '', ats: 'greenhouse', board: '', enabled: true, url: '' }

type Row = { r: FeedCompany; i: number }

/** The companies whose job boards are fetched. On a phone the list only shows them, and tapping one opens it. */
export function CompaniesTab({ data }: { data: FeedCompanies }) {
  const qc = useQueryClient()
  const [rows, setRows] = useState(data.companies)
  const [open, setOpen] = useState(-1)
  const phone = usePhone()
  const dirty = JSON.stringify(rows) !== JSON.stringify(data.companies)
  const edit = (i: number, patch: Partial<FeedCompany>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  const save = useMutation({
    mutationFn: () => api<FeedCompanies>('/feed/companies', { method: 'PUT', json: { companies: rows } }),
    onSuccess: (saved) => {
      qc.setQueryData(keys.feedCompanies, saved)
      qc.invalidateQueries({ queryKey: [...keys.feed, 'search'] })
      setRows(saved.companies)
      const dropped = rows.length - saved.companies.length
      toast.success(`${saved.companies.length} ${saved.companies.length === 1 ? 'company' : 'companies'} saved`,
        { description: dropped > 0 ? `${dropped} without a board name ${dropped === 1 ? 'was' : 'were'} left out.` : undefined })
    },
    onError: toastError,
  })

  const numbered: Row[] = rows.map((r, i) => ({ r, i }))
  const remove = ({ i }: Row) => (
    <Button size="icon-sm" variant="ghost" aria-label="Delete" onClick={() => { setOpen(-1); setRows(rows.filter((_, j) => j !== i)) }}><Trash2 /></Button>
  )
  const details: Column<Row>[] = [
    { header: 'Company', cell: ({ r, i }) => (
      <div className="flex items-center gap-1">
        <Input value={r.company} onChange={(e) => edit(i, { company: e.target.value })} aria-label="Company" placeholder="Shown on the job cards" className="h-8" dir="auto" />
        {r.url && <Button size="icon-sm" variant="ghost" asChild><a href={r.url} target="_blank" rel="noreferrer" aria-label="Open the careers page" title={r.url}><ExternalLink /></a></Button>}
      </div>
    ) },
    { header: 'Hiring system', cell: ({ r, i }) => (
      <select aria-label="Hiring system" value={r.ats} onChange={(e) => edit(i, { ats: e.target.value })} className="bg-card h-8 w-full rounded-md border px-2 text-[13px]">
        {data.systems.map((s) => <option key={s.ats} value={s.ats}>{SOURCE_LABELS[s.ats] ?? s.ats}</option>)}
      </select>
    ) },
    { header: 'Board name', cell: ({ r, i }) => (
      <Input value={r.board} onChange={(e) => edit(i, { board: e.target.value })} aria-label="Board name" placeholder={BOARD_PLACEHOLDERS[r.ats] ?? 'board name'} className="h-8 font-mono text-xs" dir="ltr" />
    ) },
    { header: 'Fetch', className: 'w-16', cell: ({ r, i }) => <Checkbox checked={r.enabled} onCheckedChange={(on) => edit(i, { enabled: on === true })} aria-label="Fetch this company" /> },
  ]
  const columns = [...details, { header: '', className: 'w-10', cell: remove }]
  const opened = phone && numbered[open]

  const howToAdd = <>
    <p>Jobs are fetched from the public job-board APIs these hiring systems publish. To add a company, open its careers page and look at where its “Apply” links go to find which one it uses and its board name.</p>
    <ul className="list-disc pl-5">
      {data.systems.map((s) => <li key={s.ats}><b className="text-foreground">{SOURCE_LABELS[s.ats] ?? s.ats}</b>: {s.help}</li>)}
    </ul>
  </>

  return (
    <div className="max-w-4xl space-y-4">
      <div className="text-muted-foreground space-y-1 text-[13px]">
        <p>Until you save your own list, the feed follows companies hiring in Israel whose job boards are public. Uncheck Fetch to skip one, or remove it.</p>
        {phone ? (
          <Collapsible>
            <CollapsibleTrigger className="text-primary min-h-10">How to add a company</CollapsibleTrigger>
            <CollapsibleContent className="space-y-1">{howToAdd}</CollapsibleContent>
          </Collapsible>
        ) : howToAdd}
      </div>
      {phone ? (
        <DataTable rows={numbered} columns={columns} rowKey={({ i }) => i} onRowClick={({ i }) => setOpen(i)} empty="No companies yet."
          card={({ r }) => (
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0"><p className="truncate font-medium" dir="auto">{r.company || r.board || 'New company'}</p>
                <p className="text-muted-foreground truncate text-[13px]">{[SOURCE_LABELS[r.ats] ?? r.ats, r.board].filter(Boolean).join(' · ')}</p></div>
              {!r.enabled && <Pill tone="muted">Skipped</Pill>}
            </div>
          )} />
      ) : (
        <div className="bg-card rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>{columns.map((c) => <TableHead key={c.header} className={c.className}>{c.header}</TableHead>)}</TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && <TableRow><TableCell colSpan={5} className="text-muted-foreground text-center">No companies yet.</TableCell></TableRow>}
              {numbered.map((row) => <TableRow key={row.i}>{columns.map((c) => <TableCell key={c.header}>{c.cell(row)}</TableCell>)}</TableRow>)}
            </TableBody>
          </Table>
        </div>
      )}
      <DetailDrawer open={!!opened} onClose={() => setOpen(-1)} title={(opened && opened.r.company) || 'New company'}
        footer={opened && <div className="flex gap-2"><Button className="flex-1" onClick={() => setOpen(-1)}>Done</Button>{remove(opened)}</div>}>
        {opened && <RowDetails row={opened} columns={details} className="gap-y-4" />}
      </DetailDrawer>
      <div className="max-md:bg-background bars-hidden:bottom-0 flex gap-2 max-md:sticky max-md:bottom-(--phone-nav) max-md:-mx-4 max-md:border-t max-md:px-4 max-md:py-2">
        <Button variant="outline" className="bg-card" onClick={() => { setRows([...rows, BLANK]); setOpen(rows.length) }}><Plus />Add a company</Button>
        <Button disabled={!dirty || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? <Loader2 className="animate-spin" /> : <Save />}Save companies
        </Button>
      </div>
    </div>
  )
}
