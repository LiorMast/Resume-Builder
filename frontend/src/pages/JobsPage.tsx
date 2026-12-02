import { Plus } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useJobs } from '@/api/hooks'
import type { JobSummary } from '@/api/types'
import { DataTable } from '@/components/DataTable'
import { FacetSelect, FilterBar, SearchInput } from '@/components/FilterBar'
import { MetricStrip } from '@/components/MetricStrip'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { AddJobDialog } from '@/features/jobs/AddJobDialog'
import { CoverageBar } from '@/features/jobs/CoverageBar'
import { LinkStart } from '@/features/jobs/LinkStart'
import { shortDate } from '@/lib/format'

function resumeState(j: JobSummary) {
  if (j.sent_at) return <span className="text-ok font-medium">Sent {shortDate(j.sent_at)}</span>
  if (j.n_versions) return `${j.n_versions} saved version${j.n_versions > 1 ? 's' : ''}`
  return <span className="text-muted-foreground">Not saved yet</span>
}

export function JobsPage() {
  const { data: jobs, isLoading } = useJobs()
  const navigate = useNavigate()
  const [dialog, setDialog] = useState<{ open: boolean; url?: string; paste?: boolean }>({ open: false })
  const [q, setQ] = useState('')
  const [sent, setSent] = useState<string[]>([])

  const add = <Button onClick={() => setDialog({ open: true })}><Plus />Add a job</Button>
  const dialogEl = <AddJobDialog open={dialog.open} startUrl={dialog.url} startPaste={dialog.paste}
    onOpenChange={(open) => setDialog({ open })} />

  if (isLoading) return null
  if (!jobs?.length) {
    return (
      <div className="mx-auto max-w-xl pt-10">
        <h1 className="text-xl font-semibold tracking-tight">Found a job? Let's add it 👍</h1>
        <p className="text-muted-foreground mt-1 mb-5">Paste its link and you'll get a resume tailored to it, built from your verified facts.</p>
        <LinkStart autoFocus onLink={(url) => setDialog({ open: true, url })} onPaste={() => setDialog({ open: true, paste: true })} />
        {dialogEl}
      </div>
    )
  }

  const needle = q.trim().toLowerCase()
  const shown = jobs.filter((j) =>
    (!needle || `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(needle))
    && (!sent.length || sent.includes(j.sent_at ? 'sent' : 'not')))
  const nSent = jobs.filter((j) => j.sent_at).length

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Jobs" description="Every job you're tailoring a resume for." actions={add} />
      <MetricStrip items={[
        { label: 'jobs', value: jobs.length },
        { label: 'resume sent', value: nSent, tone: 'ok' },
        { label: 'waiting for a resume', value: jobs.length - nSent },
      ]} />
      <div className="mb-3">
        <FilterBar active={!!q || sent.length > 0} onClear={() => { setQ(''); setSent([]) }}>
          <SearchInput value={q} onChange={setQ} placeholder="Search title, company or location" className="w-72" />
          <FacetSelect label="Resume" selected={sent} onChange={setSent}
            options={[{ value: 'sent', label: 'Sent', count: nSent }, { value: 'not', label: 'Not sent', count: jobs.length - nSent }]} />
        </FilterBar>
      </div>
      <DataTable
        rows={shown}
        rowKey={(j) => j.id}
        onRowClick={(j) => navigate(`/jobs/${j.id}`)}
        empty="No job matches these filters."
        columns={[
          { header: 'Job', cell: (j) => (
            <div dir="auto"><div className="font-medium">{j.title}</div>
              <div className="text-muted-foreground text-[13px]">{[j.company, j.location].filter(Boolean).join(', ')}</div></div>) },
          { header: 'Links', cell: (j) => <div className="text-muted-foreground text-[13px]">{j.links.map((l) => l.host).join(', ') || '—'}</div> },
          { header: 'Keywords covered', className: 'w-44', cell: (j) => j.coverage ? <CoverageBar {...j.coverage} compact /> : '—' },
          { header: 'Resume', cell: resumeState },
          { header: 'Edited', className: 'text-right', cell: (j) => <span className="text-muted-foreground">{shortDate(j.updated_at)}</span> },
        ]}
      />
      {dialogEl}
    </div>
  )
}
