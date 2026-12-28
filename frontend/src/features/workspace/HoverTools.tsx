import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/** Icon buttons at the right of a row on the paper, shown while the row is hovered or focused, and always on a phone.
 *  The row needs the `group/item relative` classes. */
export function HoverTools({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <span className={cn('absolute top-0 right-0 flex gap-0.5 font-sans opacity-0 transition-opacity group-hover/item:opacity-100 group-focus-within/item:opacity-100 max-md:-top-1 max-md:opacity-50', className)}>
      {children}
    </span>
  )
}

export function ToolButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return <Button size="icon-xs" variant="ghost" className="text-current hover:bg-current/10 hover:text-current" aria-label={label} title={label} onClick={onClick}>{children}</Button>
}
