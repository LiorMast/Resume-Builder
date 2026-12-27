import { Check, ChevronDown, Loader2 } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

interface Props {
  /** The resume's title now. */
  title: string
  /** The title the posting gives, '' when it is unclear. */
  posting: string
  /** Similar titles to offer. */
  options: string[]
  /** Gets the chosen title; '' goes back to the posting's own. */
  onPick: (title: string) => void
  /** A better title is being looked for. */
  busy?: boolean
  /** The title as the paper shows it. */
  children: React.ReactNode
}

/** The title on the paper; a click offers the posting's own, similar ones, and a field to type another. */
export function TitlePicker({ title, posting, options, onPick, busy, children }: Props) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState(title)
  const pick = (next: string) => { setOpen(false); if (next !== title) onPick(next) }
  const Icon = busy ? Loader2 : ChevronDown
  return (
    <Popover open={open} onOpenChange={(o) => { setText(title); setOpen(o) }}>
      <PopoverTrigger asChild>
        <button type="button" title="Change the title"
          className="group/title relative -mx-1.5 rounded px-1.5 transition-colors outline-none [text-align:inherit] [text-transform:inherit] hover:bg-current/6 focus-visible:ring-2 focus-visible:ring-[#2563eb]/40">
          {title ? children : <span className="opacity-60">Add a title</span>}
          <Icon className={cn('absolute top-1/2 left-full ml-0.5 size-3.5 -translate-y-1/2 opacity-40 group-hover/title:opacity-100', busy && 'animate-spin')} />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-80 space-y-2 p-2" align="start">
        <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); pick(text.trim()) }}>
          <Input value={text} onChange={(e) => setText(e.target.value)} aria-label="Resume title" placeholder={posting || 'Work it out for me'} maxLength={100} className="h-8" dir="auto" />
          <Button type="submit" size="sm" variant="outline">Use</Button>
        </form>
        <div role="listbox" aria-label="Titles to choose from">
          {[...new Set([posting, ...options])].filter(Boolean).map((t) => (
            <button key={t} type="button" role="option" aria-selected={t === title} onClick={() => pick(t)}
              className="hover:bg-accent focus-visible:bg-accent flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-[13px] outline-none">
              <Check className={cn('size-3.5 shrink-0', t !== title && 'invisible')} />
              <span className="flex-1">{t}</span>
              {t === posting && <span className="text-muted-foreground text-xs">from the posting</span>}
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  )
}
