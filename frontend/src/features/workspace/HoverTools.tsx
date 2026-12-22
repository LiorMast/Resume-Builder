import { Button } from '@/components/ui/button'

/** Icon buttons at the right of a row on the paper, shown while the row is hovered or focused.
 *  The row needs the `group/item relative` classes. */
export function HoverTools({ children }: { children: React.ReactNode }) {
  return (
    <span className="absolute top-0 right-0 flex gap-0.5 font-sans opacity-0 transition-opacity group-hover/item:opacity-100 group-focus-within/item:opacity-100">
      {children}
    </span>
  )
}

export function ToolButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return <Button size="icon-xs" variant="ghost" className="text-current hover:bg-current/10 hover:text-current" aria-label={label} title={label} onClick={onClick}>{children}</Button>
}
