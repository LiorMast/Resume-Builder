import { Check, ChevronDown, Search, X } from 'lucide-react'
import { Flyout } from '@/components/Flyout'
import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

export function SearchInput({ value, onChange, placeholder, autoFocus, className }: {
  value: string; onChange: (v: string) => void; placeholder: string; autoFocus?: boolean; className?: string
}) {
  return (
    <div className={cn('relative', className)}>
      <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2" />
      <Input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
        aria-label={placeholder} autoFocus={autoFocus} className="bg-card pl-8" dir="auto" />
    </div>
  )
}

interface FacetProps {
  label: string
  options: { value: string; label?: string; count?: number }[]
  selected: string[]
  onChange: (values: string[]) => void
  className?: string
}

/** A multi-select filter in a popover; shows how many values are chosen. */
export function FacetSelect({ label, options, selected, onChange, className }: FacetProps) {
  const toggle = (v: string) => onChange(selected.includes(v) ? selected.filter((x) => x !== v) : [...selected, v])
  return (
    <Flyout title={label} align="start" flush className="w-64" trigger={
      <Button variant="outline" size="sm" className={cn('bg-card', selected.length && 'border-foreground/30', className)}>
        {label}
        {selected.length > 0 && <span className="bg-primary text-primary-foreground rounded px-1 text-[11px]">{selected.length}</span>}
        <ChevronDown className="opacity-50" />
      </Button>
    }>
      <Command>
        {options.length > 8 && <CommandInput placeholder={`Find ${label.toLowerCase()}`} />}
        <CommandList>
          <CommandEmpty>No match.</CommandEmpty>
          <CommandGroup>
            {options.map((o) => (
              <CommandItem key={o.value} value={o.label ?? o.value} onSelect={() => toggle(o.value)}>
                <Check className={cn('size-4', selected.includes(o.value) ? 'opacity-100' : 'opacity-0')} />
                <span className="flex-1 truncate" dir="auto">{o.label ?? o.value}</span>
                {o.count !== undefined && <span className="text-muted-foreground text-xs">{o.count}</span>}
              </CommandItem>
            ))}
          </CommandGroup>
        </CommandList>
        {selected.length > 0 && (
          <button type="button" onClick={() => onChange([])}
            className="text-muted-foreground hover:text-foreground w-full border-t px-3 py-2 text-left text-xs">
            Clear {label.toLowerCase()}
          </button>
        )}
      </Command>
    </Flyout>
  )
}

interface BarProps {
  search: React.ReactNode
  /** The filters beside it. */
  children: React.ReactNode
  active: boolean
  onClear: () => void
}

/** A search box and filters in one row, with "Clear filters" when any is set. On a phone, filters that don't fit beside the
 *  box get a row of their own that scrolls sideways. */
export function FilterBar({ search, children, active, onClear }: BarProps) {
  return (
    <div className="flex flex-wrap items-center gap-2 max-md:[&>:first-child]:w-auto max-md:[&>:first-child]:min-w-1/2 max-md:[&>:first-child]:flex-1">
      {search}
      <div className="max-md:side-scroll items-center gap-2 max-md:max-w-[calc(100%+2rem)] md:contents">
        {children}
        {active && (
          <Button variant="ghost" size="sm" onClick={onClear}><X /><span className="max-md:sr-only">Clear filters</span></Button>
        )}
      </div>
    </div>
  )
}
