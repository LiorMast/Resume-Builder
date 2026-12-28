import { Pencil, Trash2 } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'
import { HoverTools, ToolButton } from './HoverTools'

interface Props {
  children: React.ReactNode
  edited: boolean
  /** It is open in the editor. */
  selected: boolean
  onEdit: () => void
  onRemove?: () => void
}

/** A summary or bullet on the paper with its tools: click to edit, remove on hover. Edited text gets a violet rule. On a phone
 *  the editor covers the lower part of the screen and has the tools, so the text moves up to stay in view. */
export function EditableItem({ children, edited, selected, onEdit, onRemove }: Props) {
  const ref = useRef<HTMLSpanElement>(null)
  const phone = usePhone()
  useEffect(() => {
    if (phone && selected) ref.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [phone, selected])
  return (
    <span ref={ref} className={cn('group/item relative -mx-1.5 block scroll-mt-16 rounded px-1.5 transition-colors hover:bg-current/6',
      edited && 'shadow-[inset_2px_0_0_var(--edit)]')}>
      <span role="button" tabIndex={0} onClick={onEdit} onKeyDown={(e) => e.key === 'Enter' && onEdit()}
        className="block cursor-text outline-none focus-visible:ring-2 focus-visible:ring-[#2563eb]/40 md:pr-14" title="Click to edit">
        {children}
      </span>
      <HoverTools className="max-md:hidden">
        <ToolButton label="Edit" onClick={onEdit}><Pencil /></ToolButton>
        {onRemove && <ToolButton label="Remove from this resume" onClick={onRemove}><Trash2 /></ToolButton>}
      </HoverTools>
    </span>
  )
}
