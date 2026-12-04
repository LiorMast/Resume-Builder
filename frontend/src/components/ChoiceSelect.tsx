import { cn } from '@/lib/utils'

interface Props {
  label: string
  value: string
  /** value → what it shows as, in the order to list them */
  options: Record<string, string>
  onChange: (value: string) => void
  /** Show the label above the select (otherwise it is only read out). */
  showLabel?: boolean
  className?: string
}

/** A native select for one choice from a fixed list, styled like the app's other selects. */
export function ChoiceSelect({ label, value, options, onChange, showLabel, className }: Props) {
  const select = (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}
      className={cn('bg-card h-8 w-full rounded-md border px-2 text-[13px]', !showLabel && className)}>
      {Object.entries(options).map(([v, text]) => <option key={v} value={v}>{text}</option>)}
    </select>
  )
  if (!showLabel) return select
  return (
    <label className={cn('block space-y-1', className)}>
      <span className="text-muted-foreground text-xs">{label}</span>
      {select}
    </label>
  )
}
