import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Plus } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useTailor } from './useTailor'

const EMPTY = { title: '', company: '', location: '', url: '', description: '' }
const FIELDS = [
  { key: 'title', label: 'Job title', required: true },
  { key: 'company', label: 'Company' },
  { key: 'location', label: 'Location' },
  { key: 'url', label: 'Link to the posting' },
] as const

/** Put a posting found anywhere else into the feed, so it is filtered and scored like the rest, and open its resume
 * to tailor. */
export function AddPostingDialog() {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(EMPTY)
  const tailor = useTailor()
  const add = useMutation({
    mutationFn: () => api<{ id: string; added: boolean }>('/feed/manual', { json: form }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.feed })
      const { description, ...rest } = form
      tailor.mutate({ ...rest, posting: description }, { onSettled: () => { setForm(EMPTY); setOpen(false) } })
    },
    onError: toastError,
  })
  const busy = add.isPending || tailor.isPending
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline" className="bg-card"><Plus />Add a posting</Button></DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add a job you found yourself</DialogTitle>
          <DialogDescription>It joins the feed, scored like the fetched ones, and opens straight in the resume tailoring page.</DialogDescription>
        </DialogHeader>
        <form id="add-posting" className="space-y-3" onSubmit={(e) => { e.preventDefault(); add.mutate() }}>
          <div className="grid gap-3 sm:grid-cols-2">
            {FIELDS.map((f) => (
              <label key={f.key} className="space-y-1 text-[13px]">
                <span className="font-medium">{f.label}{'required' in f && <span className="text-bad">*</span>}</span>
                <Input value={form[f.key]} required={'required' in f} dir={f.key === 'url' ? 'ltr' : 'auto'}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
              </label>
            ))}
          </div>
          <label className="block space-y-1 text-[13px]">
            <span className="font-medium">Description</span>
            <Textarea rows={6} value={form.description} placeholder="Paste the posting text" dir="auto"
              onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </label>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          <Button type="submit" form="add-posting" disabled={!form.title.trim() || busy}>
            {busy && <Loader2 className="animate-spin" />}Add and tailor resume
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
