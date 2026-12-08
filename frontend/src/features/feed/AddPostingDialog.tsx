import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useFollowBoard } from './useFollowBoard'

const EMPTY = { title: '', company: '', location: '', url: '', description: '' }
const FIELDS = [
  { key: 'title', label: 'Job title', required: true },
  { key: 'company', label: 'Company' },
  { key: 'location', label: 'Location' },
  { key: 'url', label: 'Link to the posting' },
] as const

/** Put a posting found anywhere else into the feed, so it is filtered and scored like the rest. */
export function AddPostingDialog() {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(EMPTY)
  const board = useFollowBoard()
  const add = useMutation({
    mutationFn: () => api<{ id: string; added: boolean }>('/feed/manual', { json: form }),
    onSuccess: (r) => {
      toast.success(r.added ? `Added “${form.title.trim()}”` : 'That posting is already in the feed')
      qc.invalidateQueries({ queryKey: keys.feed })
      board.offer(form.url, form.company)
      setForm(EMPTY)
      setOpen(false)
    },
    onError: toastError,
  })
  return (
    <>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger asChild><Button variant="outline" className="bg-card"><Plus />Add a posting</Button></DialogTrigger>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Add a job you found yourself</DialogTitle>
            <DialogDescription>It joins the feed and is scored like the fetched ones. To build a resume for it now, use Add a job instead.</DialogDescription>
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
            <Button type="submit" form="add-posting" disabled={!form.title.trim() || add.isPending}>
              {add.isPending && <Loader2 className="animate-spin" />}Add to the feed
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {board.dialog}
    </>
  )
}
