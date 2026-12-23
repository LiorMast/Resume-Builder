import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'

interface Props {
  trigger: React.ReactNode
  title: string
  description: React.ReactNode
  confirm: string
  destructive?: boolean
  /** The confirm button is off, such as while something in `children` is still missing. */
  disabled?: boolean
  /** What to fill in before confirming, if anything. */
  children?: React.ReactNode
  onConfirm: () => void
}

/** Asks before something that cannot be undone. The confirm button names the action. */
export function ConfirmDialog({ trigger, title, description, confirm, destructive, disabled, children, onConfirm }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {children}
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant={destructive ? 'destructive' : 'default'} disabled={disabled} onClick={() => { setOpen(false); onConfirm() }}>
            {confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
