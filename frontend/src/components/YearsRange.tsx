import { Input } from '@/components/ui/input'

type Years = number | null
const parse = (v: string): Years => (v === '' ? null : Math.max(0, Math.min(50, Math.round(Number(v)))))

/** A "from … to …" pair of year inputs; an empty box sets no bound. */
export function YearsRange({ from, to, onChange }: { from: Years; to: Years; onChange: (from: Years, to: Years) => void }) {
  return (
    <div className="flex items-center gap-2 text-[13px]">
      <Input type="number" min={0} max={50} placeholder="from" aria-label="At least this many years" className="bg-card h-8"
        value={from ?? ''} onChange={(e) => onChange(parse(e.target.value), to)} />
      <span className="text-muted-foreground">to</span>
      <Input type="number" min={0} max={50} placeholder="any" aria-label="At most this many years" className="bg-card h-8"
        value={to ?? ''} onChange={(e) => onChange(from, parse(e.target.value))} />
    </div>
  )
}
