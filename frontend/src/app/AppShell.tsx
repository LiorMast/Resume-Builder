import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Briefcase, FileText, Library, Moon, Plus, RefreshCw, Rss, Send, Settings, Settings2, Sun, Tags, User } from 'lucide-react'
import { NavLink, Outlet } from 'react-router'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { toastError, useApplications, useJobs, useMeta } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { setTheme, useTheme } from '@/lib/theme'
import { cn } from '@/lib/utils'

const NAV = [
  { to: '/', label: 'Add a job', icon: Plus, end: true },
  { to: '/jobs', label: 'Jobs', icon: Briefcase },
  { to: '/resumes', label: 'Resumes', icon: FileText },
  { to: '/library/parts', label: 'Parts', icon: Library, group: 'Library' },
  { to: '/library/keywords', label: 'Keywords', icon: Tags, group: 'Library' },
  { to: '/profile', label: 'Profile', icon: User },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/feed', label: 'Job feed', icon: Rss, end: true, group: 'Find jobs' },
  { to: '/feed/setup', label: 'Job search setup', icon: Settings2, group: 'Find jobs' },
  { to: '/applications', label: 'Applications', icon: Send },
]

function NavItem({ to, label, icon: Icon, small, end, badge }: { to: string; label: string; icon?: typeof Briefcase; small?: boolean; end?: boolean; badge?: number }) {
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
    <div className="bg-warn/10 text-foreground flex flex-wrap items-center justify-between gap-2 border-b px-6 py-2 text-[13px]">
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
  const theme = useTheme()
  return (
    <div className="flex min-h-svh">
      <aside className="bg-card/60 sticky top-0 hidden h-svh w-56 shrink-0 flex-col border-r px-3 py-4 md:flex">
        <div className="mb-5 px-2.5 text-[15px] font-semibold tracking-tight">Resume Builder</div>
        <nav className="flex flex-col gap-0.5" aria-label="Main">
          <NavItem {...NAV[0]} />
          <NavItem {...NAV[1]} />
          {jobs?.slice(0, 5).map((j) => (
            <NavItem key={j.id} to={`/jobs/${j.id}`} label={j.company ? `${j.title} · ${j.company}` : j.title} small />
          ))}
          <NavItem {...NAV[9]} badge={needs} />
          <NavItem {...NAV[2]} />
          <div className="text-muted-foreground mt-3 mb-1 px-2.5 text-xs">Find jobs</div>
          <NavItem {...NAV[7]} />
          <NavItem {...NAV[8]} />
          <div className="text-muted-foreground mt-3 mb-1 px-2.5 text-xs">Library</div>
          <NavItem {...NAV[3]} />
          <NavItem {...NAV[4]} />
          <div className="mt-3" />
          <NavItem {...NAV[5]} />
          <NavItem {...NAV[6]} />
        </nav>
        <div className="text-muted-foreground mt-auto space-y-3 px-2.5 text-xs">
          {meta && <p>{meta.parts.toLocaleString()} parts · {meta.keywords} keywords</p>}
          <button type="button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            className="hover:text-foreground flex items-center gap-2">
            {theme === 'dark' ? <Sun className="size-4" /> : <Moon className="size-4" />}
            {theme === 'dark' ? 'Light mode' : 'Dark mode'}
          </button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <nav className="bg-card flex gap-1 overflow-x-auto border-b px-3 py-2 md:hidden" aria-label="Main">
          {NAV.map((n) => <NavItem key={n.to} to={n.to} label={n.label} icon={n.icon} end={n.end} badge={n.to === '/applications' ? needs : undefined} />)}
        </nav>
        <RebuildBanner />
        <main className="flex-1 px-4 py-6 md:px-8"><Outlet /></main>
      </div>
    </div>
  )
}
