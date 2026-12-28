import { useApplications, useRecipes } from '@/api/hooks'
import type { ApplicationSummary } from '@/api/types'
import { DataTable } from '@/components/DataTable'
import { EmptyState } from '@/components/EmptyState'
import { ApplicationChip } from '@/features/apply/ApplicationChip'
import { bucket, siteLabel } from '@/lib/apply'
import { dateTime } from '@/lib/format'

const GROUPS = [
  { key: 'needs', title: 'Needs you' }, { key: 'progress', title: 'In progress' }, { key: 'sent', title: 'Sent' }, { key: 'other', title: 'Other' },
] as const

/** Every application, grouped by what it asks of you. */
export function QueueTab({ selected, onOpen }: { selected: number | null; onOpen: (id: number) => void }) {
  const { data, isLoading } = useApplications()
  const { data: recipes } = useRecipes()
  if (isLoading) return null
  if (!data?.applications.length) {
    return <EmptyState title="No applications yet">Open a job and press Send application: it shows up here while it's filled and sent.</EmptyState>
  }
  return (
    <div className="space-y-6">
      {GROUPS.map((g) => {
        const rows = data.applications.filter((a) => bucket(a.status) === g.key)
        return rows.length > 0 && (
          <section key={g.key} className="space-y-2">
            <h2 className="text-[13px] font-medium">{g.title} <span className="text-muted-foreground">{rows.length}</span></h2>
            <DataTable<ApplicationSummary>
              rows={rows}
              rowKey={(a) => a.id}
              selectedKey={selected}
              onRowClick={(a) => onOpen(a.id)}
              card={(a) => (
                <div className="space-y-1">
                  <div className="flex items-start justify-between gap-3" dir="auto">
                    <div className="min-w-0"><div className="font-medium">{a.job_title}</div>
                      <div className="text-muted-foreground truncate text-[13px]">{[a.company, siteLabel(a.recipe, recipes)].filter(Boolean).join(' · ')}{a.dry_run && ' · dry run'}</div></div>
                    <ApplicationChip application={a} />
                  </div>
                  {(a.needs || a.error) && <p className="text-muted-foreground line-clamp-2 text-[13px]">{a.needs || a.error}</p>}
                </div>)}
              columns={[
                { header: 'Job', cell: (a) => (
                  <div dir="auto"><div className="font-medium">{a.job_title}</div><div className="text-muted-foreground text-[13px]">{a.company}</div></div>) },
                { header: 'Site', cell: (a) => <span className="text-[13px]">{siteLabel(a.recipe, recipes)}{a.dry_run && ' · dry run'}</span> },
                { header: 'Status', cell: (a) => <ApplicationChip application={a} /> },
                { header: 'What it needs', className: 'max-w-80', cell: (a) => (
                  <span className="text-muted-foreground line-clamp-2 text-[13px]">{a.needs || a.error || '—'}</span>) },
                { header: 'Updated', className: 'text-right', cell: (a) => <span className="text-muted-foreground text-[13px]">{dateTime(a.updated_at)}</span> },
              ]}
            />
          </section>
        )
      })}
    </div>
  )
}
