import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp } from 'lucide-react'
import type { Theme } from '@/api/types'
import { Button } from '@/components/ui/button'
import { CONTACT, fromLayout, type Layout, layoutOf, SECTIONS } from '@/lib/paperLayout'

type Place = Pick<Theme, 'first' | 'side'>

const nameOf = (heading: string) => (heading === CONTACT ? 'Contact details' : heading.charAt(0) + heading.slice(1).toLowerCase())

/** The layout with a section one place earlier (-1) or later (1) in its column. */
function shifted(layout: Layout, column: keyof Layout, at: number, by: number): Layout {
  const list = [...layout[column]]
  list.splice(at + by, 0, ...list.splice(at, 1))
  return { ...layout, [column]: list }
}

/** The layout with a section in the other column: last in the side column, or back in its usual place in the main one. */
function moved({ main, side }: Layout, heading: string): Layout {
  if (!side.includes(heading)) return { main: main.filter((h) => h !== heading), side: [...side, heading] }
  const rest = side.filter((h) => h !== heading)
  if (heading === CONTACT) return { main, side: rest }
  const next = main.findIndex((h) => SECTIONS.indexOf(h) > SECTIONS.indexOf(heading))
  return { main: main.toSpliced(next < 0 ? main.length : next, 0, heading), side: rest }
}

function Tool({ label, disabled, onClick, children }: { label: string; disabled?: boolean; onClick: () => void; children: React.ReactNode }) {
  return <Button type="button" size="icon-xs" variant="ghost" aria-label={label} title={label} disabled={disabled} onClick={onClick}>{children}</Button>
}

/** The order of the resume's sections and which are in a side column. */
export function SectionOrder({ first, side, onChange }: Place & { onChange: (place: Place) => void }) {
  const layout = layoutOf({ first, side })
  const set = (next: Layout) => onChange(fromLayout(next))
  const row = (heading: string, column: keyof Layout, i: number) => {
    const name = nameOf(heading)
    const last = layout[column].length - 1
    return (
      <li key={heading} className="bg-card flex items-center gap-0.5 rounded-md border py-0.5 pr-0.5 pl-2.5">
        <span className="min-w-0 flex-1 truncate">{name}</span>
        <Tool label={`Move ${name} up`} disabled={i === 0} onClick={() => set(shifted(layout, column, i, -1))}><ArrowUp /></Tool>
        <Tool label={`Move ${name} down`} disabled={i === last} onClick={() => set(shifted(layout, column, i, 1))}><ArrowDown /></Tool>
        {column === 'main'
          ? <Tool label={`Move ${name} to the side column`} onClick={() => set(moved(layout, heading))}><ArrowRight /></Tool>
          : <Tool label={`Move ${name} to the ${heading === CONTACT ? 'header' : 'main column'}`} onClick={() => set(moved(layout, heading))}><ArrowLeft /></Tool>}
      </li>
    )
  }
  return (
    <div className="space-y-3">
      <div>
        <p className="text-muted-foreground mb-1 text-xs">Main column, below the summary</p>
        <ul className="space-y-1">
          {!side.includes(CONTACT) && (
            <li className="flex items-center gap-0.5 rounded-md border border-dashed py-0.5 pr-0.5 pl-2.5">
              <span className="min-w-0 flex-1 truncate">Contact details <span className="text-muted-foreground">(in the header)</span></span>
              <Tool label="Move Contact details to the side column" onClick={() => set(moved(layout, CONTACT))}><ArrowRight /></Tool>
            </li>
          )}
          {layout.main.map((h, i) => row(h, 'main', i))}
        </ul>
      </div>
      <div>
        <p className="text-muted-foreground mb-1 text-xs">Side column</p>
        {layout.side.length > 0
          ? <><ul className="space-y-1">{layout.side.map((h, i) => row(h, 'side', i))}</ul>
            <p className="text-muted-foreground mt-1.5 text-xs">Some hiring systems misread two columns.</p></>
          : <p className="text-muted-foreground rounded-md border border-dashed px-2.5 py-2 text-xs">Empty, so there is one column. The arrows above move a section here.</p>}
      </div>
    </div>
  )
}
