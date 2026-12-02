import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'

interface Props {
  trigger: React.ReactNode
  title: string
  description: React.ReactNode
  confirm: string
  destructive?: boolean
  onConfirm: () => void
}

/** Asks before something that cannot be undone. The confirm button names the action. */
export function ConfirmDialog({ trigger, title, description, confirm, destructive, onConfirm }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant={destructive ? 'destructive' : 'default'} onClick={() => { setOpen(false); onConfirm() }}>
            {confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
