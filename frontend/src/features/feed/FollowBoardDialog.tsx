import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useFeedCompanies } from '@/api/hooks'
import type { BoardSuggestion, FeedCompanies } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { BOARD_PLACEHOLDERS, SOURCE_LABELS } from '@/lib/labels'

/** Follow the job board a pasted link comes from: prefilled, asking for what the link did not say. */
export function FollowBoardDialog({ suggestion, onClose }: { suggestion: BoardSuggestion; onClose: () => void }) {
  const qc = useQueryClient()
  const systems = useFeedCompanies().data?.systems
  const [form, setForm] = useState({ company: suggestion.company, board: suggestion.board })
  const system = SOURCE_LABELS[suggestion.ats] ?? suggestion.ats
  const name = form.company.trim() || 'this company'

  const follow = useMutation({
    mutationFn: () => api<FeedCompanies>('/feed/companies', { json: { ...form, ats: suggestion.ats, url: suggestion.url } }),
    onSuccess: (saved) => {
      qc.setQueryData(keys.feedCompanies, saved)
      qc.invalidateQueries({ queryKey: [...keys.feed, 'search'] })
      toast.success(`Following ${name}`, { description: 'Its jobs come into the feed with the next fetch.' })
      onClose()
    },
    onError: toastError,
  })
  const skip = useMutation({
    mutationFn: () => api('/feed/boards/skip', { json: { key: suggestion.key } }),
    onSuccess: onClose,
    onError: toastError,
  })

  const fields = [
    { key: 'company', label: 'Company', placeholder: 'Shown on the job cards', dir: 'auto' },
    { key: 'board', label: `${system} board`, placeholder: BOARD_PLACEHOLDERS[suggestion.ats] ?? 'board name', dir: 'ltr',
      help: systems?.find((s) => s.ats === suggestion.ats)?.help },
  ] as const

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Follow {name}’s jobs in the feed?</DialogTitle>
          <DialogDescription>
            This job is on {suggestion.ats === 'careers_page' ? 'a careers site' : system}, which the job feed doesn’t follow yet.
            {suggestion.check.length > 0 && ' Fill in the highlighted fields we couldn’t read from the link.'}
          </DialogDescription>
        </DialogHeader>
        <form id="follow-board" className="space-y-3" onSubmit={(e) => { e.preventDefault(); follow.mutate() }}>
          {fields.map((f) => {
            const check = suggestion.check.includes(f.key)
            return (
              <label key={f.key} className="block space-y-1 text-[13px]">
                <span className="font-medium">{f.label}<span className="text-bad">*</span>{check && <span className="text-warn ml-1.5 font-normal">please check</span>}</span>
                <Input value={form[f.key]} required placeholder={f.placeholder} dir={f.dir}
                  className={cn(f.key === 'board' && 'font-mono text-xs', check && 'border-warn')}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
                {'help' in f && f.help && check && <span className="text-muted-foreground block">{f.help}</span>}
              </label>
            )
          })}
        </form>
        <DialogFooter className="sm:justify-between">
          <Button variant="ghost" disabled={skip.isPending} onClick={() => skip.mutate()}>Don’t ask again</Button>
          <div className="flex gap-2">
            <Button variant="ghost" onClick={onClose}>Not now</Button>
            <Button type="submit" form="follow-board" disabled={!form.company.trim() || !form.board.trim() || follow.isPending}>
              {follow.isPending ? <Loader2 className="animate-spin" /> : <Plus />}Follow
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
