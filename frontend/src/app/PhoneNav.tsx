import { Menu, Plus } from 'lucide-react'
import { useState } from 'react'
import { matchPath, NavLink, useLocation } from 'react-router'
import { useMeta } from '@/api/hooks'
import { Drawer } from '@/components/ui/drawer'
import { cn } from '@/lib/utils'
import { PAGES } from './nav'
import { ThemeSwitch } from './ThemeSwitch'

const MORE = [PAGES.profile, PAGES.resumes, PAGES.themes, PAGES.setup, PAGES.parts, PAGES.keywords, PAGES.settings]

const tab = (on: boolean) => cn('relative flex h-full flex-1 flex-col items-center justify-center gap-0.5 text-[11px]', on ? 'text-primary font-medium' : 'text-muted-foreground')
const row = (on: boolean) => cn('flex min-h-12 w-full items-center gap-3 rounded-lg px-3 text-[15px]', on && 'bg-accent font-medium')

function Tab({ page, label, badge }: { page: typeof PAGES.feed | typeof PAGES.jobs; label: string; badge?: number }) {
  return (
    <NavLink to={page.to} end={'end' in page} className={({ isActive }) => tab(isActive)}>
      <page.icon className="size-5" />{label}
      {!!badge && (
        <span className="bg-warn absolute top-1 left-1/2 ml-1.5 min-w-4 rounded-full px-1 text-center text-[10px] leading-4 font-semibold text-white" aria-label={`${badge} waiting for you`}>{badge}</span>
      )}
    </NavLink>
  )
}

/** The phone's navigation bar: the pages used most, and a drawer with the rest. It slides away while scrolling down. */
export function PhoneNav({ needs }: { needs?: number }) {
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  const { data: meta } = useMeta()
  const inMore = MORE.some((p) => matchPath({ path: p.to, end: false }, pathname))
  return (
    <nav aria-label="Main" className="bg-card bars-hidden:translate-y-full fixed inset-x-0 bottom-0 z-40 flex h-(--phone-nav) items-stretch border-t pb-[env(safe-area-inset-bottom)] transition-transform duration-200 md:hidden">
      <Tab page={PAGES.feed} label="Feed" />
      <Tab page={PAGES.jobs} label="Jobs" />
      <NavLink to={PAGES.add.to} aria-label={PAGES.add.label} className="grid flex-1 place-items-center">
        <span className="bg-primary text-primary-foreground grid size-11 place-items-center rounded-full shadow-sm"><Plus className="size-6" /></span>
      </NavLink>
      <Tab page={PAGES.applications} label="Applications" badge={needs} />
      <Drawer open={open} onOpenChange={setOpen} title="More" trigger={
        <button type="button" className={tab(inMore)}><Menu className="size-5" />More</button>
      }>
        <div className="-mx-2">
          {MORE.map((p) => (
            <NavLink key={p.to} to={p.to} onClick={() => setOpen(false)} className={({ isActive }) => row(isActive)}><p.icon className="text-muted-foreground size-5" />{p.label}</NavLink>
          ))}
          <ThemeSwitch className={cn(row(false), 'mt-1 border-t [&_svg]:size-5')} />
        </div>
        {meta && <p className="text-muted-foreground px-1 pt-2 text-xs">{meta.parts.toLocaleString()} parts · {meta.keywords} keywords</p>}
      </Drawer>
    </nav>
  )
}
