import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { isObj, type Json, mentionsEntry, type Obj, problemSections, sectionTitle } from '@/lib/profile'
import { ENTRY_SECTIONS, entryHeadline, SECTIONS, unconfirmedCount } from '@/lib/profileSections'
import { cn } from '@/lib/utils'

/** Keys that are not list items: `skills` and `softSkills` are edited with the Skills item. */
const HIDDEN = new Set(['$schema', 'skills', 'softSkills', 'skillInventory', 'basics', 'languages', ...ENTRY_SECTIONS])

interface Row { key: string; title: string; subtitle?: string; toCheck?: number; bad?: boolean }

interface Props {
  profile: Obj
  problems: string[]
  selected: string
  onSelect: (key: string) => void
  onAdd: (section: string) => void
  className?: string
}

const list = (v: Json | undefined): Obj[] => (Array.isArray(v) ? v.filter(isObj) : [])

/** Everything in the profile, grouped: each entry with its title, place and years, and what needs a look. */
export function ProfileList({ profile, problems, selected, onSelect, onAdd, className }: Props) {
  const bad = problemSections(problems, profile)
  const basics = isObj(profile.basics ?? null) ? profile.basics as Obj : {}
  const languages = list(profile.languages).map((l) => String(l.language ?? '')).filter(Boolean)
  const skills = list(profile.skillInventory)
  const soft = list(profile.softSkills)
  const more = Object.keys(profile).filter((k) => !HIDDEN.has(k))

  return (
    <nav aria-label="Profile" className={cn('bg-card space-y-4 rounded-lg border p-2 md:sticky md:top-4 md:max-h-[calc(100vh-2rem)] md:overflow-y-auto', className)}>
      <Group title="About you">
        <Item row={{ key: 'basics', title: String(basics.name || 'Basics'), subtitle: String(basics.label ?? ''), bad: bad.has('basics') }} selected={selected} onSelect={onSelect} />
        <Item row={{ key: 'languages', title: 'Languages', subtitle: languages.join(', '), bad: bad.has('languages') }} selected={selected} onSelect={onSelect} />
      </Group>

      {ENTRY_SECTIONS.map((section) => {
        const entries = list(profile[section])
        return (
          <Group key={section} title={SECTIONS[section].title} count={entries.length}
            action={<Button variant="ghost" size="icon-xs" aria-label={`Add a ${SECTIONS[section].singular}`} title={`Add a ${SECTIONS[section].singular}`}
              onClick={() => onAdd(section)} className={cn(selected === `new:${section}` && 'bg-accent')}><Plus /></Button>}>
            {entries.map((e) => {
              const id = String(e.id ?? '')
              return <Item key={id} row={{ key: `${section}:${id}`, ...entryHeadline(section, e), toCheck: unconfirmedCount(e),
                bad: problems.some((p) => mentionsEntry(p, id)) }} selected={selected} onSelect={onSelect} />
            })}
            {entries.length === 0 && (
              <button type="button" onClick={() => onAdd(section)} className="text-muted-foreground hover:text-foreground w-full rounded-md px-2.5 py-1.5 text-left text-[13px]">
                Add your first {SECTIONS[section].singular}
              </button>
            )}
          </Group>
        )
      })}

      <Group title="Skills">
        <Item row={{ key: 'skills', title: 'Skills and soft skills', subtitle: `${skills.length} skills, ${soft.length} soft skills`,
          bad: ['skillInventory', 'skills', 'softSkills'].some((k) => bad.has(k)) }} selected={selected} onSelect={onSelect} />
      </Group>

      {more.length > 0 && (
        <Group title="More">
          {more.map((k) => <Item key={k} row={{ key: k, title: sectionTitle(k), bad: bad.has(k) }} selected={selected} onSelect={onSelect} />)}
        </Group>
      )}
    </nav>
  )
}

function Group({ title, count, action, children }: { title: string; count?: number; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="space-y-0.5">
      <header className="flex h-7 items-center gap-1.5 px-2.5">
        <h2 className="text-muted-foreground flex-1 text-xs font-medium">{title}{count !== undefined && <span className="tabular-nums"> ({count})</span>}</h2>
        {action}
      </header>
      {children}
    </section>
  )
}

function Item({ row, selected, onSelect }: { row: Row; selected: string; onSelect: (key: string) => void }) {
  const current = row.key === selected
  return (
    <button type="button" onClick={() => onSelect(row.key)} aria-current={current ? 'true' : undefined}
      className={cn('flex w-full items-start gap-2 rounded-md px-2.5 py-1.5 text-left max-md:active:bg-accent max-md:min-h-11', current ? 'bg-accent' : 'hover:bg-accent/60')}>
      <span className="min-w-0 flex-1">
        <span className={cn('block truncate text-[13.5px] max-md:text-[15px]', current && 'font-medium')} dir="auto">{row.title}</span>
        {row.subtitle && <span className="text-muted-foreground block truncate text-xs" dir="auto">{row.subtitle}</span>}
      </span>
      {!!row.toCheck && <span className="bg-warn/15 text-warn mt-0.5 shrink-0 rounded-full px-1.5 text-[11px] tabular-nums" title="Unconfirmed facts to check">{row.toCheck} to check</span>}
      {row.bad && <span className="bg-bad mt-2 size-1.5 shrink-0 rounded-full" role="img" aria-label="has problems" />}
    </button>
  )
}
