import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Circle, FlaskConical, LogIn, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useJobs, useRecipes } from '@/api/hooks'
import type { ApplicationSummary, RecipeInfo, RecordedRecipe } from '@/api/types'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DataTable, type Column } from '@/components/DataTable'
import { Pill } from '@/components/Pill'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { ComputerNote } from './ComputerNote'
import { RecordDialog } from './RecordDialog'

const Trust = ({ trusted }: { trusted: boolean }) =>
  trusted ? <Pill tone="ok">Trusted</Pill> : <Pill tone="muted">Not trusted yet</Pill>

/** How each site is applied on: the built-in recipes and the macros you recorded. */
export function MacrosTab({ onOpen }: { onOpen: (applicationId: number) => void }) {
  const qc = useQueryClient()
  const { data } = useRecipes()
  const [dialog, setDialog] = useState<'record' | 'sign-in' | null>(null)
  const [testing, setTesting] = useState<RecordedRecipe | null>(null)
  const remove = useMutation({
    mutationFn: (key: string) => api(`/recipes/${encodeURIComponent(key)}`, { method: 'DELETE' }),
    onSuccess: () => { toast.success('Macro deleted'); qc.invalidateQueries({ queryKey: keys.recipes }) },
    onError: toastError,
  })

  const builtin: Column<RecipeInfo>[] = [
    { header: 'Hiring system', cell: (r) => <span className="font-medium">{r.name}</span> },
    { header: 'Status', className: 'w-40', cell: (r) => <Trust trusted={r.trusted} /> },
  ]
  const recorded: Column<RecordedRecipe>[] = [
    {
      header: 'Macro',
      cell: (r) => (
        <div><p className="font-medium" dir="auto">{r.name}</p><p className="text-muted-foreground font-mono text-xs">{r.pattern}</p></div>
      ),
    },
    { header: 'Steps', className: 'w-16', cell: (r) => r.steps.length },
    { header: 'Status', className: 'w-36', cell: (r) => <Trust trusted={r.trusted} /> },
    {
      header: '',
      className: 'w-44 text-right',
      cell: (r) => (
        <div className="flex justify-end gap-1">
          <Button size="sm" variant="outline" className="h-7" onClick={() => setTesting(r)}><FlaskConical />Test</Button>
          <ConfirmDialog title={`Delete “${r.name}”?`} confirm="Delete" destructive onConfirm={() => remove.mutate(r.key)}
            description="Applications on this site go back to the generic recipe, which always stops for review."
            trigger={<Button size="icon" variant="ghost" className="size-7" aria-label={`Delete ${r.name}`}><Trash2 className="size-3.5" /></Button>} />
        </div>
      ),
    },
  ]

  return (
    <div className="space-y-5">
      <p className="text-muted-foreground max-w-3xl text-[13px]">
        Built-in recipes fill the hiring systems most postings use. For any other site, sign in once in the app's
        browser, then record what you do to apply: the app replays it with your field bank's values. A site is trusted
        (Automatic may send without review) after its first submission you approved.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => setDialog('record')}><Circle className="fill-current" />Record a macro</Button>
        <Button size="sm" variant="outline" onClick={() => setDialog('sign-in')}><LogIn />Sign in to a site</Button>
      </div>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold">Your macros</h2>
        <DataTable rows={data?.recorded ?? []} columns={recorded} rowKey={(r) => r.key}
          empty="No macros yet: record one for a site the built-in recipes don't cover." />
      </section>
      <section className="space-y-2">
        <h2 className="text-sm font-semibold">Built in</h2>
        <DataTable rows={data?.builtin ?? []} columns={builtin} rowKey={(r) => r.key} />
      </section>

      {dialog === 'record' && <RecordDialog onClose={() => setDialog(null)} />}
      {dialog === 'sign-in' && <SignInDialog onClose={() => setDialog(null)} />}
      {testing && <TestDialog macro={testing} onClose={() => setTesting(null)} onStarted={(id) => { setTesting(null); onOpen(id) }} />}
    </div>
  )
}

/** Open the app's browser on a site so you can sign in; the session is kept for applying and recording. */
function SignInDialog({ onClose }: { onClose: () => void }) {
  const [url, setUrl] = useState('')
  const open = useMutation({
    mutationFn: () => api('/recipes/sign-in', { json: { url: url.trim() } }),
    onSuccess: () => { toast.success('A browser window opened: sign in there, then close it.'); onClose() },
    onError: toastError,
  })
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Sign in to a site</DialogTitle>
          <DialogDescription>The app's browser keeps you signed in. Let Chrome save the password too: the app signs in with it when the site asks again.</DialogDescription>
        </DialogHeader>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); open.mutate() }}>
          <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.example.co.il/login"
            aria-label="Sign-in page" className="bg-card" autoFocus />
          <ComputerNote />
          <DialogFooter><Button type="submit" disabled={!url.trim() || open.isPending}>Open the browser</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** A dry run of the macro on a job you pick: it fills the form, never sends, and opens for review. */
function TestDialog({ macro, onClose, onStarted }: { macro: RecordedRecipe; onClose: () => void; onStarted: (id: number) => void }) {
  const qc = useQueryClient()
  const { data: jobs } = useJobs()
  const [jobId, setJobId] = useState('')
  const run = useMutation({
    mutationFn: () => api<ApplicationSummary>(`/recipes/${encodeURIComponent(macro.key)}/test`, { json: { job_id: Number(jobId) } }),
    onSuccess: (app) => { qc.invalidateQueries({ queryKey: keys.applications }); onStarted(app.id) },
    onError: toastError,
  })
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Test “{macro.name}”</DialogTitle>
          <DialogDescription>A dry run on one of your jobs: the form is filled, never sent.</DialogDescription>
        </DialogHeader>
        <select aria-label="Job" className="bg-card h-9 w-full rounded-md border px-2 text-[13px]" value={jobId}
          onChange={(e) => setJobId(e.target.value)}>
          <option value="">Choose a job</option>
          {(jobs ?? []).map((j) => <option key={j.id} value={j.id}>{j.title}{j.company && ` · ${j.company}`}</option>)}
        </select>
        <DialogFooter><Button disabled={!jobId || run.isPending} onClick={() => run.mutate()}>Run the dry run</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
