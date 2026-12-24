interface Props {
  label: string
  /** #rrggbb */
  value: string
  onChange: (value: string) => void
}

/** A colour with its label and code; clicking it opens the browser's own picker. */
export function ColorField({ label, value, onChange }: Props) {
  return (
    <label className="flex min-w-0 items-center gap-2.5">
      <input type="color" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}
        className="size-8 shrink-0 cursor-pointer rounded-md border bg-transparent p-0.5" />
      <span className="min-w-0 leading-tight">
        <span className="block">{label}</span>
        <span className="text-muted-foreground font-mono text-xs">{value}</span>
      </span>
    </label>
  )
}
