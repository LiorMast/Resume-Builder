import { Trash2 } from 'lucide-react'
import { HoverTools, ToolButton } from './HoverTools'

/** A row on the paper (an entry's title, a skill category) that can be removed from this resume. */
export function RemovableRow({ children, label, onRemove }: { children: React.ReactNode; label: string; onRemove: () => void }) {
  return (
    <div className="group/item relative -mx-1.5 rounded px-1.5 pr-8 transition-colors hover:bg-[#f2f4f8]">
      {children}
      <HoverTools><ToolButton label={label} onClick={onRemove}><Trash2 /></ToolButton></HoverTools>
    </div>
  )
}
