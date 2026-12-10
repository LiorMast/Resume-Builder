import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'

const PRESENT = 'Present'

/** From and to years as the profile stores them ("2024", "Present"), with a box for one that is still going on. */
export function YearsField({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
  const present = to === PRESENT
  const year = 'bg-card h-8 w-24 tabular-nums'
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="space-y-1">
        <span className="text-muted-foreground block text-xs">From</span>
        <Input value={from} inputMode="numeric" placeholder="2024" className={year} onChange={(e) => onChange(e.target.value, to)} />
      </label>
      <label className="space-y-1">
        <span className="text-muted-foreground block text-xs">To</span>
        <Input value={present ? '' : to} inputMode="numeric" placeholder={present ? 'Now' : '2025'} disabled={present} className={year}
          onChange={(e) => onChange(from, e.target.value)} />
      </label>
      <label className="flex h-8 items-center gap-2 text-[13px]">
        <Checkbox checked={present} onCheckedChange={(on) => onChange(from, on === true ? PRESENT : '')} />Ongoing
      </label>
    </div>
  )
}
