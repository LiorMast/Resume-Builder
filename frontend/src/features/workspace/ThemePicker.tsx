import { Palette } from 'lucide-react'
import type { Resume, Theme } from '@/api/types'
import { ResumeThumbnail } from '@/components/ResumeThumbnail'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

interface Props {
  resume: Resume
  themes: Theme[]
  value: string
  onPick: (id: string) => void
  /** What else can be done with the theme in use, below the pictures. */
  footer?: React.ReactNode
}

/** Choose the resume's theme, from pictures of this resume in each one. */
export function ThemePicker({ resume, themes, value, onPick, footer }: Props) {
  return (
    <Popover>
      <PopoverTrigger asChild><Button variant="outline" size="sm" className="bg-card"><Palette />Theme</Button></PopoverTrigger>
      <PopoverContent align="end" className="flex max-h-(--radix-popover-content-available-height) w-[min(560px,calc(100vw-2rem))] flex-col p-0">
        <div className="min-h-0 overflow-y-auto p-4">
          <div role="radiogroup" aria-label="Resume theme" className="grid grid-cols-[repeat(auto-fill,minmax(153px,1fr))] gap-4">
            {themes.map((t) => (
              <div key={t.id} className={cn('relative w-[153px] space-y-1.5 rounded-sm', t.id === value && 'ring-primary ring-offset-popover ring-2 ring-offset-4')}>
                <ResumeThumbnail resume={resume} theme={t} />
                <button type="button" role="radio" aria-checked={t.id === value} onClick={() => t.id !== value && onPick(t.id)}
                  className="block text-left text-[13px] font-medium after:absolute after:inset-0">{t.name}</button>
                <p className="text-muted-foreground text-xs">{t.description}</p>
              </div>
            ))}
          </div>
          <p className="text-muted-foreground mt-4 text-xs">For the PDF and the applications sent with it. The Word file always looks like Classic.</p>
        </div>
        {footer && <div className="flex flex-wrap items-center gap-2 border-t px-4 py-3">{footer}</div>}
      </PopoverContent>
    </Popover>
  )
}
