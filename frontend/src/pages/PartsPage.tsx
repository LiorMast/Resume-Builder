import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, qs } from '@/api/client'
import type { IndexRow, Part } from '@/api/types'
import { DataTable } from '@/components/DataTable'
import { DetailDrawer } from '@/components/DetailDrawer'
import { FacetSelect, FilterBar, SearchInput } from '@/components/FilterBar'
import { PageHeader } from '@/components/PageHeader'
import { StatusBadge } from '@/components/StatusBadge'
import { sectionLabel } from '@/lib/labels'

type Facet = 'status' | 'section' | 'entity' | 'track' | 'lang'
const FACETS: { key: Facet; label: string }[] = [
  { key: 'status', label: 'Status' }, { key: 'section', label: 'Section' }, { key: 'entity', label: 'Job or project' },
  { key: 'track', label: 'Track' }, { key: 'lang', label: 'Language' },
]
const EMPTY: Record<Facet, string[]> = { status: [], section: [], entity: [], track: [], lang: [] }
const text = (p: Part) => (p.label ? `${p.label}: ${p.text}` : p.text)

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><dt className="text-muted-foreground text-xs">{label}</dt><dd className="mt-0.5">{children || '—'}</dd></div>
}

export function PartsPage() {
  const [q, setQ] = useState('')
  const [facets, setFacets] = useState(EMPTY)
  const [kw, setKw] = useState<string[]>([])
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<Part | null>(null)
  const params = { q, ...facets, kw, page, page_size: 50 }
  const { data } = useQuery({
    queryKey: ['parts', params],
    queryFn: () => api<{ total: number; rows: Part[]; facets: Record<Facet, Record<string, number>> }>(`/parts${qs(params)}`),
    placeholderData: keepPreviousData,
  })
  const { data: index } = useQuery({ queryKey: ['keywords'], queryFn: () => api<{ index: IndexRow[] }>('/keywords') })
  const set = (f: Partial<typeof facets>) => { setFacets({ ...facets, ...f }); setPage(1) }
  const active = !!q || kw.length > 0 || Object.values(facets).some((v) => v.length)

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Parts" description="Every summary, bullet, project and skills line found in your resumes, with its fact-check status." />
      <div className="mb-3">
        <FilterBar active={active} onClear={() => { setQ(''); setFacets(EMPTY); setKw([]); setPage(1) }}
          search={<SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Words in the text" className="w-64" />}>
          {FACETS.map((f) => (
            <FacetSelect key={f.key} label={f.label} selected={facets[f.key]} onChange={(v) => set({ [f.key]: v })}
              options={Object.entries(data?.facets[f.key] ?? {}).map(([value, count]) => ({ value, count, label: f.key === 'section' ? sectionLabel(value) : value }))} />
          ))}
          <FacetSelect label="Has all keywords" selected={kw} onChange={(v) => { setKw(v); setPage(1) }}
            options={(index?.index ?? []).map((k) => ({ value: k.keyword }))} />
        </FilterBar>
      </div>
      <DataTable rows={data?.rows ?? []} rowKey={(p) => p.part_id} onRowClick={setOpen} selectedKey={open?.part_id}
        empty="No part matches these filters."
        card={(p) => (
          <div className="space-y-1.5">
            <p className="line-clamp-3 leading-snug" dir="auto">{text(p)}</p>
            <div className="text-muted-foreground flex items-center gap-2 text-xs"><StatusBadge status={p.status} />
              <span className="truncate">{[sectionLabel(p.section), p.entity, `used in ${p.uses}`].filter(Boolean).join(' · ')}</span></div>
          </div>)}
        page={data && { page, size: 50, total: data.total, onPage: setPage }}
        columns={[
          { header: 'Text', cell: (p) => <p className="max-w-xl whitespace-normal" dir="auto">{text(p)}</p> },
          { header: 'Section', cell: (p) => sectionLabel(p.section) },
          { header: 'Job or project', cell: (p) => p.entity },
          { header: 'Status', cell: (p) => <StatusBadge status={p.status} /> },
          { header: 'Used in', className: 'text-right', cell: (p) => <span className="tabular-nums">{p.uses}</span> },
        ]} />
      <DetailDrawer open={!!open} onClose={() => setOpen(null)} title={open ? `${sectionLabel(open.section)}${open.entity ? ` at ${open.entity}` : ''}` : ''}>
        {open && (
          <div className="space-y-4">
            <p className="text-[15px] leading-relaxed" dir="auto">{text(open)}</p>
            <div className="flex items-center gap-2"><StatusBadge status={open.status} /><span className="text-muted-foreground text-[13px]">{open.status_note}</span></div>
            <dl className="grid grid-cols-2 gap-4 text-[13px]">
              <Field label="Keywords">{open.keywords.join(', ')}</Field>
              <Field label="Profile facts">{open.profile_facts.join(', ')}</Field>
              <Field label="Claim group">{open.claim_group}</Field>
              <Field label="Tracks">{open.tracks.join(', ')}</Field>
              <Field label={`Used in ${open.uses} resume${open.uses === 1 ? '' : 's'}`}>{open.first_seen} to {open.last_seen}</Field>
              <Field label="Part id"><code className="text-xs">{open.part_id}</code></Field>
            </dl>
            <Field label={`Source files (${open.sources.length})`}>
              <ul className="space-y-0.5 text-[13px]">{open.sources.map((s) => <li key={s} dir="auto">{s}</li>)}</ul>
            </Field>
          </div>
        )}
      </DetailDrawer>
    </div>
  )
}
