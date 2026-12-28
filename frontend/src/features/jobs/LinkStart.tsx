import { ArrowRight, ClipboardPaste } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

/** The first step of adding a job: paste its link, or choose to paste the posting itself. */
export function LinkStart({ onLink, onPaste, autoFocus }: { onLink: (url: string) => void; onPaste: () => void; autoFocus?: boolean }) {
  const [url, setUrl] = useState('')
  return (
    <div className="space-y-4">
      <form
        className="rounded-lg border bg-card p-4"
        onSubmit={(e) => { e.preventDefault(); if (url.trim()) onLink(url.trim()) }}
      >
        <label htmlFor="job-link" className="font-medium">Job link</label>
        <p className="text-muted-foreground mb-3 text-[13px]">LinkedIn, AllJobs, Drushim or a company site: the address of the job page itself.</p>
        <div className="flex gap-2 max-md:flex-col">
          <Input id="job-link" type="url" inputMode="url" value={url} autoFocus={autoFocus} dir="ltr"
            placeholder="https://www.linkedin.com/jobs/view/…" onChange={(e) => setUrl(e.target.value)} />
          <Button type="submit" disabled={!url.trim()}>Continue<ArrowRight /></Button>
        </div>
      </form>
      <div className="text-muted-foreground flex items-center gap-3 text-xs"><span className="h-px flex-1 bg-border" />or<span className="h-px flex-1 bg-border" /></div>
      <Button variant="outline" className="w-full bg-card" onClick={onPaste}><ClipboardPaste />Paste the posting text or a screenshot</Button>
    </div>
  )
}
