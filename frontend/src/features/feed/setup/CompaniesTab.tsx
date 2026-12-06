import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Loader2, Plus, Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { FeedCompanies, FeedCompany } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { SOURCE_LABELS } from '@/lib/labels'

const BLANK: FeedCompany = { company: '', ats: 'greenhouse', board: '', enabled: true, url: '' }
const BOARD_PLACEHOLDERS: Record<string, string> = {
  comeet: 'COMPANY_UID:TOKEN',
  smartrecruiters: 'COMPANY_ID or COMPANY_ID:GB',
  jobvite: 'company or company:Country',
  successfactors: 'careers.example.com or careers.example.com:GB',
  radancy: 'jobs.example.com/en/location/…',
  careers_page: 'www.example.com/careers',
  linkedin: 'COMPANY_ID or COMPANY_ID:Location',
}

/** The companies whose job boards are fetched. */
export function CompaniesTab({ data }: { data: FeedCompanies }) {
  const qc = useQueryClient()
  const [rows, setRows] = useState(data.companies)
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

  return (
    <div className="max-w-4xl space-y-4">
      <div className="text-muted-foreground space-y-1 text-[13px]">
        <p>Until you save your own list, the feed follows companies hiring in Israel whose job boards are public. Uncheck Fetch to skip one, or remove it.</p>
        <p>Jobs are fetched from the public job-board APIs these hiring systems publish. To add a company, open its careers page and look at where its “Apply” links go to find which one it uses and its board name.</p>
        <ul className="list-disc pl-5">
          {data.systems.map((s) => <li key={s.ats}><b className="text-foreground">{SOURCE_LABELS[s.ats] ?? s.ats}</b>: {s.help}</li>)}
        </ul>
      </div>
      <div className="bg-card rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Company</TableHead><TableHead>Hiring system</TableHead><TableHead>Board name</TableHead>
              <TableHead className="w-16">Fetch</TableHead><TableHead className="w-10" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 && <TableRow><TableCell colSpan={5} className="text-muted-foreground text-center">No companies yet.</TableCell></TableRow>}
            {rows.map((r, i) => (
              <TableRow key={i}>
                <TableCell>
                  <div className="flex items-center gap-1">
                    <Input value={r.company} onChange={(e) => edit(i, { company: e.target.value })} aria-label="Company" placeholder="Shown on the job cards" className="h-8" dir="auto" />
                    {r.url && <Button size="icon-sm" variant="ghost" asChild><a href={r.url} target="_blank" rel="noreferrer" aria-label="Open the careers page" title={r.url}><ExternalLink /></a></Button>}
                  </div>
                </TableCell>
                <TableCell>
                  <select aria-label="Hiring system" value={r.ats} onChange={(e) => edit(i, { ats: e.target.value })} className="bg-card h-8 w-full rounded-md border px-2 text-[13px]">
                    {data.systems.map((s) => <option key={s.ats} value={s.ats}>{SOURCE_LABELS[s.ats] ?? s.ats}</option>)}
                  </select>
                </TableCell>
                <TableCell><Input value={r.board} onChange={(e) => edit(i, { board: e.target.value })} aria-label="Board name" placeholder={BOARD_PLACEHOLDERS[r.ats] ?? 'board name'} className="h-8 font-mono text-xs" dir="ltr" /></TableCell>
                <TableCell><Checkbox checked={r.enabled} onCheckedChange={(on) => edit(i, { enabled: on === true })} aria-label="Fetch this company" /></TableCell>
                <TableCell><Button size="icon-sm" variant="ghost" aria-label="Delete" onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 /></Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <div className="flex gap-2">
        <Button variant="outline" className="bg-card" onClick={() => setRows([...rows, BLANK])}><Plus />Add a company</Button>
        <Button disabled={!dirty || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? <Loader2 className="animate-spin" /> : <Save />}Save companies
        </Button>
      </div>
    </div>
  )
}
