import { ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useVersions } from '@/api/hooks'
import type { VersionSummary } from '@/api/types'
import { DataTable } from '@/components/DataTable'
import { DetailDrawer } from '@/components/DetailDrawer'
import { EmptyState } from '@/components/EmptyState'
import { FacetSelect, FilterBar, SearchInput } from '@/components/FilterBar'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { VersionPreview } from '@/features/resumes/VersionPreview'
import { dateTime } from '@/lib/format'

const host = (url: string | null) => (url ? new URL(url).hostname.replace(/^www\./, '') : '')

export function ResumesPage() {
  const { data: versions, isLoading } = useVersions()
  const [q, setQ] = useState('')
  const [sent, setSent] = useState<string[]>([])
  const [open, setOpen] = useState<VersionSummary | null>(null)
  if (isLoading) return null
  if (!versions?.length) return <EmptyState title="No saved resumes yet">Each time you download or save a job's resume, a copy is kept here with the job and link it was made for.</EmptyState>

  const needle = q.trim().toLowerCase()
  const shown = versions.filter((v) => (!needle || `${v.job_title} ${v.company} ${v.title}`.toLowerCase().includes(needle))
    && (!sent.length || sent.includes(v.sent ? 'sent' : 'not')))
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Resumes" description="Every resume you saved or downloaded, with the job and posting it was made for." />
      <div className="mb-3">
        <FilterBar active={!!q || sent.length > 0} onClear={() => { setQ(''); setSent([]) }}
          search={<SearchInput value={q} onChange={setQ} placeholder="Search job or company" className="w-72" />}>
          <FacetSelect label="Sent" selected={sent} onChange={setSent}
            options={[{ value: 'sent', label: 'Sent' }, { value: 'not', label: 'Not sent' }]} />
        </FilterBar>
      </div>
      <DataTable rows={shown} rowKey={(v) => v.id} onRowClick={setOpen} selectedKey={open?.id} empty="No resume matches these filters."
        card={(v) => (
          <div className="flex items-start justify-between gap-3" dir="auto">
            <div className="min-w-0"><div className="font-medium">{v.job_title}</div>
              <div className="text-muted-foreground truncate text-[13px]">{[v.company, dateTime(v.saved_at)].filter(Boolean).join(' · ')}</div></div>
            {v.sent && <span className="text-ok text-[13px] font-medium">Sent</span>}
          </div>)}
        columns={[
          { header: 'Saved', cell: (v) => <span className="whitespace-nowrap">{dateTime(v.saved_at)}</span> },
          { header: 'Job', cell: (v) => <div dir="auto"><div className="font-medium">{v.job_title}</div><div className="text-muted-foreground text-[13px]">{v.company}</div></div> },
          { header: 'Posting from', cell: (v) => <span className="text-muted-foreground">{host(v.link) || '—'}</span> },
          { header: 'Sent', cell: (v) => (v.sent ? <span className="text-ok font-medium">Sent</span> : '') },
          { header: 'Keywords', className: 'text-right', cell: (v) => <span className="tabular-nums">{v.posting_keywords.length}</span> },
        ]} />
      <DetailDrawer open={!!open} onClose={() => setOpen(null)} wide title={open ? `${open.job_title}${open.company ? ` at ${open.company}` : ''}` : ''}>
        {open && <VersionPreview versionId={open.id} actions={<>
          <Button asChild size="sm" variant="outline"><Link to={`/jobs/${open.job_id}`}>Open the job</Link></Button>
          {open.link && <Button asChild size="sm" variant="outline"><a href={open.link} target="_blank" rel="noreferrer"><ExternalLink />Posting</a></Button>}
        </>} />}
      </DetailDrawer>
    </div>
  )
}
