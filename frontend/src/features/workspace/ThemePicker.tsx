import { Palette } from 'lucide-react'
import type { Resume, Theme } from '@/api/types'
import { ResumePaper } from '@/components/ResumePaper'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

/** The top of the resume in a theme, as a small picture of its first page. */
function Thumbnail({ resume, theme }: { resume: Resume; theme: Theme }) {
  return (
    <div aria-hidden inert className="h-[198px] w-[153px] shrink-0 overflow-hidden rounded-sm border bg-white">
      <ResumePaper resume={resume} theme={theme} print
        className="origin-top-left scale-[0.1875]" style={{ width: '8.5in', minHeight: '11in' }} />
    </div>
  )
}

/** Choose the resume's theme, from pictures of this resume in each one. */
export function ThemePicker({ resume, themes, value, onPick }: { resume: Resume; themes: Theme[]; value: string; onPick: (id: string) => void }) {
  return (
    <Popover>
      <PopoverTrigger asChild><Button variant="outline" size="sm" className="bg-card"><Palette />Theme</Button></PopoverTrigger>
      <PopoverContent align="end" role="radiogroup" aria-label="Resume theme"
        className="grid max-h-(--radix-popover-content-available-height) w-[min(560px,calc(100vw-2rem))] grid-cols-[repeat(auto-fill,minmax(153px,1fr))] gap-4 overflow-y-auto">
        {themes.map((t) => (
          <div key={t.id} className={cn('relative w-[153px] space-y-1.5 rounded-sm', t.id === value && 'ring-primary ring-2 ring-offset-4')}>
            <Thumbnail resume={resume} theme={t} />
            <button type="button" role="radio" aria-checked={t.id === value} onClick={() => t.id !== value && onPick(t.id)}
              className="block text-left text-[13px] font-medium after:absolute after:inset-0">{t.name}</button>
            <p className="text-muted-foreground text-xs">{t.description}</p>
          </div>
        ))}
        <p className="text-muted-foreground col-span-full text-xs">For the PDF and the applications sent with it. The Word file always looks like Classic.</p>
      </PopoverContent>
    </Popover>
  )
}
