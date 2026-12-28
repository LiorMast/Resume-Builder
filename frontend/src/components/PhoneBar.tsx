import { ChevronLeft, EllipsisVertical } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { ToolList } from '@/components/ToolList'
import { Button } from '@/components/ui/button'
import { Drawer } from '@/components/ui/drawer'

interface Props {
  title: React.ReactNode
  /** The page the back arrow goes to; without it there is no arrow. */
  back?: string
  /** Buttons that go behind ⋮. */
  more?: React.ReactNode
  /** What always shows on the right. */
  children?: React.ReactNode
}

/** The slim bar at the top of a page on a phone. It slides away while scrolling down. */
export function PhoneBar({ title, back, more, children }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <header className="bg-background/95 bars-hidden:-translate-y-full sticky top-0 z-30 -mx-4 mb-3 flex h-12 items-center gap-0.5 border-b px-2 backdrop-blur transition-transform duration-200">
      {back && <Button asChild variant="ghost" size="icon"><Link to={back} aria-label="Back"><ChevronLeft className="size-5" /></Link></Button>}
      <h1 className="min-w-0 flex-1 truncate px-2 text-[17px] font-semibold tracking-tight" dir="auto">{title}</h1>
      {children}
      {more && (
        <Drawer open={open} onOpenChange={setOpen} title="More" trigger={<Button variant="ghost" size="icon" aria-label="More actions"><EllipsisVertical className="size-5" /></Button>}>
          <ToolList onPick={() => setOpen(false)}>{more}</ToolList>
        </Drawer>
      )}
    </header>
  )
}
