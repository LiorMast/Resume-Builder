import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '@/api/client'
import type { IndexRow } from '@/api/types'
import { DataTable } from '@/components/DataTable'
import { DetailDrawer } from '@/components/DetailDrawer'
import { FacetSelect, FilterBar, SearchInput } from '@/components/FilterBar'
import { MetricStrip } from '@/components/MetricStrip'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/EmptyState'

export function KeywordsPage() {
  const { data } = useQuery({ queryKey: ['keywords'], queryFn: () => api<{ index: IndexRow[]; categories: string[] }>('/keywords') })
  const [q, setQ] = useState('')
  const [cats, setCats] = useState<string[]>([])
  const [open, setOpen] = useState<IndexRow | null>(null)
  if (!data) return null
  if (!data.index.length) return <EmptyState title="No keyword index yet">Rebuild the parts in Settings to see how well your resumes cover each keyword.</EmptyState>

  const needle = q.trim().toLowerCase()
  const shown = data.index.filter((k) => (!cats.length || cats.includes(k.category))
    && (!needle || k.keyword.toLowerCase().includes(needle) || k.aliases.toLowerCase().includes(needle)))
  const backed = data.index.filter((k) => k.n_verified > 0).length
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Keywords" description="The dictionary postings are matched against, and how much verified evidence you have for each keyword." />
      <MetricStrip items={[
        { label: 'keywords', value: data.index.length },
        { label: 'backed by a verified sentence', value: backed, tone: 'ok' },
        { label: 'with no verified evidence', value: data.index.length - backed, tone: 'bad' },
      ]} />
      <div className="mb-3">
        <FilterBar active={!!q || cats.length > 0} onClear={() => { setQ(''); setCats([]) }}
          search={<SearchInput value={q} onChange={setQ} placeholder="Keyword or alias" className="w-64" />}>
          <FacetSelect label="Category" selected={cats} onChange={setCats}
            options={data.categories.map((c) => ({ value: c, count: data.index.filter((k) => k.category === c).length }))} />
        </FilterBar>
      </div>
      <DataTable rows={shown} rowKey={(k) => k.keyword} onRowClick={setOpen} selectedKey={open?.keyword} empty="No keyword matches."
        card={(k) => (
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0"><div className="font-medium">{k.keyword}</div>
              <div className="text-muted-foreground truncate text-[13px]">{[k.category, k.profile_tier].filter(Boolean).join(' · ')}</div></div>
            <span className={`shrink-0 text-[13px] tabular-nums ${k.n_verified ? 'text-muted-foreground' : 'text-bad'}`}>{k.n_verified} of {k.n_parts} verified</span>
          </div>)}
        columns={[
          { header: 'Keyword', cell: (k) => <span className="font-medium">{k.keyword}</span> },
          { header: 'Category', cell: (k) => k.category },
          { header: 'In your profile', cell: (k) => k.profile_tier || <span className="text-muted-foreground">—</span> },
          { header: 'Verified sentences', className: 'text-right', cell: (k) => <span className={`tabular-nums ${k.n_verified ? '' : 'text-bad'}`}>{k.n_verified}</span> },
          { header: 'All sentences', className: 'text-right', cell: (k) => <span className="tabular-nums">{k.n_parts}</span> },
          { header: 'Resumes', className: 'text-right', cell: (k) => <span className="tabular-nums">{k.n_resumes}</span> },
        ]} />
      <DetailDrawer open={!!open} onClose={() => setOpen(null)} title={open?.keyword}
        description={open && `${open.category} · ${open.n_verified} verified of ${open.n_parts} sentences`}>
        {open && (
          <div className="space-y-4 text-[13px]">
            <div><p className="text-muted-foreground text-xs">Matches these words</p><p dir="auto">{open.aliases.split('; ').join(', ')}</p></div>
            <div><p className="text-muted-foreground text-xs">Found in sections</p><p>{open.sections || '—'}</p></div>
            {open.n_verified > 0 && (
              <Link className="text-primary hover:underline" to={`/library/parts`}>See the parts that mention it</Link>
            )}
            <p className="text-muted-foreground">To change aliases or categories, edit the dictionary in <Link to="/settings" className="text-primary hover:underline">Settings</Link>, then rebuild.</p>
          </div>
        )}
      </DetailDrawer>
    </div>
  )
}
