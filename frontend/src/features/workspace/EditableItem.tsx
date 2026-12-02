import { Pencil, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface Props {
  children: React.ReactNode
  edited: boolean
  onEdit: () => void
  onRemove?: () => void
}

/** A summary or bullet on the paper with its tools: click to edit, remove on hover. Edited text gets a violet rule. */
export function EditableItem({ children, edited, onEdit, onRemove }: Props) {
  return (
    <span className={cn('group/item relative -mx-1.5 block rounded px-1.5 transition-colors hover:bg-[#f2f4f8]',
      edited && 'shadow-[inset_2px_0_0_var(--edit)]')}>
      <span role="button" tabIndex={0} onClick={onEdit} onKeyDown={(e) => e.key === 'Enter' && onEdit()}
        className="block cursor-text pr-14 outline-none focus-visible:ring-2 focus-visible:ring-[#2563eb]/40" title="Click to edit">
        {children}
      </span>
      <span className="absolute top-0 right-0 flex gap-0.5 font-sans opacity-0 transition-opacity group-hover/item:opacity-100 group-focus-within/item:opacity-100">
        <Button size="icon-xs" variant="ghost" className="text-[#444] hover:bg-white" aria-label="Edit" onClick={onEdit}><Pencil /></Button>
        {onRemove && <Button size="icon-xs" variant="ghost" className="text-[#444] hover:bg-white" aria-label="Remove from this resume" onClick={onRemove}><Trash2 /></Button>}
      </span>
    </span>
  )
}
