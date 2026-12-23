import { useState } from 'react'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

/** "It failed…": asks what went wrong with an application the app took for sent, or couldn't tell about. */
export function MarkFailed({ onConfirm }: { onConfirm: (details: string) => void }) {
  const [details, setDetails] = useState('')
  return (
    <ConfirmDialog trigger={<Button size="sm" variant="outline">It failed…</Button>} title="Mark it as failed?"
      confirm="Mark as failed" destructive disabled={!details.trim()} onConfirm={() => onConfirm(details.trim())}
      description="Claude looks into it with what you write here and prepares a fix if it can. Nothing is sent again until you press Retry.">
      <Textarea aria-label="What went wrong?" value={details} onChange={(e) => setDetails(e.target.value)} dir="auto" autoFocus
        className="max-h-60" placeholder="What went wrong? Such as: no confirmation email came, or the CV was missing." />
    </ConfirmDialog>
  )
}
