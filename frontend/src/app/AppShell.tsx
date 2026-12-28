import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type LucideIcon, RefreshCw } from 'lucide-react'
import { NavLink, Outlet, ScrollRestoration, useLocation } from 'react-router'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { toastError, useApplications, useJobs, useMeta } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { BatchWindow } from '@/features/apply/BatchWindow'
import { useHideOnScroll } from '@/lib/useHideOnScroll'
import { cn } from '@/lib/utils'
import { PAGES } from './nav'
import { PhoneNav } from './PhoneNav'
import { ThemeSwitch } from './ThemeSwitch'

function NavItem({ to, label, icon: Icon, small, end, badge }: { to: string; label: string; icon?: LucideIcon; small?: boolean; end?: boolean; badge?: number }) {
  return (
    <NavLink
      to={to}
      end={end || small}
      className={({ isActive }) => cn(
        'flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13.5px] transition-colors',
        isActive ? 'bg-accent text-foreground font-medium' : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
        small && 'py-1 pl-9 text-[13px]',
      )}
    >
      {Icon && <Icon className="size-4" />}
      <span className="truncate" dir="auto">{label}</span>
      {!!badge && <span className="bg-warn/15 text-warn ml-auto rounded-full px-1.5 text-xs font-medium" aria-label={`${badge} waiting for you`}>{badge}</span>}
    </NavLink>
  )
}

/** Tells you when the parts no longer reflect the profile or dictionary, and fixes it in one click. */
function RebuildBanner() {
  const { data: meta } = useMeta()
  const qc = useQueryClient()
  const rebuild = useMutation({
    mutationFn: () => api<{ exit_code: number; output: string }>('/rebuild', { json: {} }),
    onSuccess: (r) => {
      if (r.exit_code === 0) toast.success('Parts rebuilt')
      else toast.error('The rebuild failed. See Settings for the output.')
      qc.invalidateQueries()
    },
    onError: toastError,
  })
  if (!meta?.rebuild_needed) return null
  return (
    <div className="bg-warn/10 text-foreground flex flex-wrap items-center justify-between gap-2 border-b px-6 py-2 text-[13px] max-md:px-4">
      <span>The profile or keyword dictionary changed since the last rebuild, so part statuses and keywords may be out of date.</span>
      <Button size="sm" variant="outline" className="bg-card" disabled={rebuild.isPending} onClick={() => rebuild.mutate()}>
        <RefreshCw className={cn(rebuild.isPending && 'animate-spin')} />{rebuild.isPending ? 'Rebuilding…' : 'Rebuild parts'}
      </Button>
    </div>
  )
}

export function AppShell() {
  const { data: jobs } = useJobs()
  const { data: applications } = useApplications()
  const { data: meta } = useMeta()
  const needs = applications?.needs_you
  useHideOnScroll(useLocation().pathname)
  return (
    <div className="flex min-h-svh">
      <aside className="bg-card/60 sticky top-0 hidden h-svh w-56 shrink-0 flex-col border-r px-3 py-4 md:flex">
        <div className="mb-5 px-2.5 text-[15px] font-semibold tracking-tight">Resume Builder</div>
        <nav className="flex flex-col gap-0.5" aria-label="Main">
          <NavItem {...PAGES.feed} />
          <NavItem {...PAGES.setup} />
          <div className="mt-3" />
          <NavItem {...PAGES.add} />
          <NavItem {...PAGES.jobs} />
          {jobs?.slice(0, 5).map((j) => (
            <NavItem key={j.id} to={`/jobs/${j.id}`} label={j.company ? `${j.title} · ${j.company}` : j.title} small />
          ))}
          <NavItem {...PAGES.applications} badge={needs} />
          <NavItem {...PAGES.resumes} />
          <NavItem {...PAGES.themes} />
          <div className="text-muted-foreground mt-3 mb-1 px-2.5 text-xs">Library</div>
          <NavItem {...PAGES.parts} />
          <NavItem {...PAGES.keywords} />
          <div className="mt-3" />
          <NavItem {...PAGES.profile} />
          <NavItem {...PAGES.settings} />
        </nav>
        <div className="text-muted-foreground mt-auto space-y-3 px-2.5 text-xs">
          {meta && <p>{meta.parts.toLocaleString()} parts · {meta.keywords} keywords</p>}
          <ThemeSwitch className="hover:text-foreground flex items-center gap-2" />
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <RebuildBanner />
        <main className="flex-1 px-4 pt-6 pb-[calc(var(--dock)+1.5rem)] max-md:pt-0 md:px-8"><Outlet /></main>
      </div>
      <BatchWindow />
      <PhoneNav needs={needs} />
      {/* A page opens at its top, and one you come back to where you left it. */}
      <ScrollRestoration getKey={(l) => l.pathname + l.search} />
    </div>
  )
}
