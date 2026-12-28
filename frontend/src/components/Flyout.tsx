import { Drawer } from '@/components/ui/drawer'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'

interface Props {
  /** The button that opens it. */
  trigger: React.ReactElement
  /** Heads the drawer on a phone. */
  title: string
  open?: boolean
  onOpenChange?: (open: boolean) => void
  align?: 'start' | 'center' | 'end'
  /** The content brings its own space around it. */
  flush?: boolean
  /** The popover's size and layout. */
  className?: string
  children: React.ReactNode
}

/** A few controls that open from a button: a popover beside it on the PC, a drawer on a phone. */
export function Flyout({ trigger, title, open, onOpenChange, align, flush, className, children }: Props) {
  if (usePhone()) return <Drawer open={open} onOpenChange={onOpenChange} trigger={trigger} title={title} flush={flush}>{children}</Drawer>
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent align={align} className={cn(flush && 'p-0', className)}>{children}</PopoverContent>
    </Popover>
  )
}
