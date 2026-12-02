import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'

interface Props {
  value: string
  onSave: (value: string) => void
  placeholder: string
  className?: string
  required?: boolean
}

/** Text that turns into a field on click; saves on Enter or leaving the field, Esc cancels.
 *  An invisible copy of the text sizes the field, so it is exactly as wide as what it shows. */
export function InlineEdit({ value, onSave, placeholder, className, required }: Props) {
  const [draft, setDraft] = useState(value)
  useEffect(() => setDraft(value), [value])
  const commit = () => {
    const v = draft.trim()
    if (v === value || (required && !v)) setDraft(value)
    else onSave(v)
  }
  const box = 'col-start-1 row-start-1 rounded-md px-1'
  return (
    <span className={cn('-mx-1 inline-grid max-w-full align-top', className)}>
      <span aria-hidden className={cn(box, 'invisible whitespace-pre')}>{draft || placeholder}&nbsp;</span>
      <input
        value={draft}
        size={1}
        placeholder={placeholder}
        aria-label={placeholder}
        dir="auto"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
          if (e.key === 'Escape') { setDraft(value); setTimeout(() => (e.target as HTMLInputElement).blur()) }
        }}
        className={cn(box, 'placeholder:text-muted-foreground hover:bg-accent focus:bg-card focus:ring-ring/50 w-full min-w-0 bg-transparent outline-none focus:ring-2')}
      />
    </span>
  )
}
