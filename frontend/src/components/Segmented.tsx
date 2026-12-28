import { cn } from '@/lib/utils'

interface Props {
  label: string
  value: string
  options: readonly string[]
  onChange: (value: string) => void
  /** Classes for the selected option (defaults to a neutral highlight). */
  tone?: (option: string) => string
}

/** A small row of buttons for one choice from a few: a radio group that shows every option at once. */
export function Segmented({ label, value, options, onChange, tone }: Props) {
  return (
    <div className="flex shrink-0 rounded-md border p-0.5 max-md:shrink" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o} type="button" role="radio" aria-checked={value === o} onClick={() => onChange(o)}
          className={cn('rounded px-2 py-1 text-xs max-md:min-h-9 max-md:flex-1 max-md:px-2.5 max-md:text-[13px]', value === o ? cn('bg-accent font-medium', tone?.(o)) : 'text-muted-foreground hover:text-foreground')}>
          {o}
        </button>
      ))}
    </div>
  )
}
