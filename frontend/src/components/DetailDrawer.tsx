import { Drawer } from '@/components/ui/drawer'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'

interface Props {
  open: boolean
  onClose: () => void
  title: React.ReactNode
  description?: React.ReactNode
  children: React.ReactNode
  wide?: boolean
  /** Stays below the content while that scrolls. */
  footer?: React.ReactNode
}

/** The details of one row: a panel that slides in from the right, or from the bottom on a phone. */
export function DetailDrawer({ open, onClose, title, description, children, wide, footer }: Props) {
  const phone = usePhone()
  if (phone) return <Drawer open={open} onOpenChange={(o) => !o && onClose()} title={title} description={description} footer={footer}>{children}</Drawer>
  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className={cn('w-full gap-0 overflow-y-auto', wide ? 'sm:max-w-3xl' : 'sm:max-w-lg')}>
        <SheetHeader className="border-b">
          <SheetTitle dir="auto">{title}</SheetTitle>
          {description && <SheetDescription>{description}</SheetDescription>}
        </SheetHeader>
        <div className="p-4">{children}</div>
        {footer && <div className="bg-background sticky bottom-0 mt-auto border-t p-4">{footer}</div>}
      </SheetContent>
    </Sheet>
  )
}
