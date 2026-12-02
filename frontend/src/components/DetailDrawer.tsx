import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { cn } from '@/lib/utils'

interface Props {
  open: boolean
  onClose: () => void
  title: React.ReactNode
  description?: React.ReactNode
  children: React.ReactNode
  wide?: boolean
}

/** A panel that slides in from the right with the details of one row. */
export function DetailDrawer({ open, onClose, title, description, children, wide }: Props) {
  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className={cn('w-full gap-0 overflow-y-auto', wide ? 'sm:max-w-3xl' : 'sm:max-w-lg')}>
        <SheetHeader className="border-b">
          <SheetTitle dir="auto">{title}</SheetTitle>
          {description && <SheetDescription>{description}</SheetDescription>}
        </SheetHeader>
        <div className="p-4">{children}</div>
      </SheetContent>
    </Sheet>
  )
}
