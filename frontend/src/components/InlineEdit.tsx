import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'

interface Props {
  value: string
  onSave: (value: string) => void
  placeholder: string
  className?: string
  required?: boolean
  /** Wrap long text over several lines (Enter still saves). */
  multiline?: boolean
}

/** Text that turns into a field on click; saves on Enter or leaving the field, Esc cancels.
 *  An invisible copy of the text sizes the field, so it is exactly as wide (or, multiline, as tall) as what it shows. */
export function InlineEdit({ value, onSave, placeholder, className, required, multiline }: Props) {
  const [draft, setDraft] = useState(value)
  useEffect(() => setDraft(value), [value])
  const commit = () => {
    const v = draft.trim()
    if (v === value || (required && !v)) setDraft(value)
    else onSave(v)
  }
  const box = 'col-start-1 row-start-1 rounded-md px-1 max-md:py-2'
  const field = {
    value: draft,
    placeholder,
    'aria-label': placeholder,
    dir: 'auto',
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setDraft(e.target.value),
    onBlur: commit,
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if (e.key === 'Enter') { e.preventDefault(); e.currentTarget.blur() }
      if (e.key === 'Escape') { setDraft(value); setTimeout(() => (e.target as HTMLElement).blur()) }
    },
    className: cn(box, 'placeholder:text-muted-foreground hover:bg-accent focus:bg-card focus:ring-ring/50 w-full min-w-0 bg-transparent outline-none focus:ring-2',
      multiline && 'resize-none overflow-hidden'),
  }
  return (
    <span className={cn('-mx-1 max-w-full align-top max-md:text-base', multiline ? 'grid' : 'inline-grid', className)}>
      <span aria-hidden className={cn(box, 'invisible', multiline ? 'break-words whitespace-pre-wrap' : 'whitespace-pre')}>{draft || placeholder}&nbsp;</span>
      {multiline ? <textarea rows={1} {...field} /> : <input size={1} {...field} />}
    </span>
  )
}
