import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, ExternalLink, Loader2, Play, RotateCcw, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useApplication, useRecipes } from '@/api/hooks'
import type { Application } from '@/api/types'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DetailDrawer } from '@/components/DetailDrawer'
import { Pill } from '@/components/Pill'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { AnswerRow } from '@/features/apply/AnswerRow'
import { ComputerNote } from '@/features/apply/ComputerNote'
import { DiagnosisDetails } from '@/features/apply/DiagnosisDetails'
import { MarkFailed } from '@/features/apply/MarkFailed'
import { type AnswerEdits, approvalPayload, canApprove, isActive, isSent, siteLabel, STATUS_LABEL, statusTone } from '@/lib/apply'
import { dateTime } from '@/lib/format'
import { usePhone } from '@/lib/usePhone'

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="space-y-2"><h3 className="text-[13px] font-medium">{title}</h3>{children}</section>
}

/** One application: what it needs from you, why it failed and what was tried, its answers (editable while it waits for
 * review), the resume it sends, the newest screenshot and its log. */
export function ReviewPanel({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: app } = useApplication(id)
  const { data: recipes } = useRecipes()
  const qc = useQueryClient()
  const phone = usePhone()
  const [edits, setEdits] = useState<AnswerEdits>({})
  const [code, setCode] = useState('')
  useEffect(() => { setEdits({}); setCode('') }, [id])

  const act = useMutation({
    mutationFn: ({ path, json }: { path: string; json?: object; done: string }) =>
      api<Application>(`/applications/${id}/${path}`, { json: json ?? {} }),
    onSuccess: ({ job_id }, { done }) => {
      for (const key of [keys.application(id), keys.applications, keys.jobs, keys.job(job_id)]) qc.invalidateQueries({ queryKey: key })
      toast.success(done)
    },
    onError: toastError,
  })
  const run = (path: string, done: string, json?: object) => act.mutate({ path, done, json })

  const shot = app && [...app.events].reverse().find((e) => e.has_shot)
  const answers = new Map(app?.answers.map((a) => [a.qid, a]))
  const reviewing = app?.status === 'review'
  // A batch job's resume is built when its turn comes, which its log then says.
  const unbuilt = app && app.batch !== null && !app.events.some((e) => e.kind === 'resume')

  // Always in reach on a phone: at the bottom of the drawer.
  const actions = app && (
    <div className="flex flex-wrap gap-1.5 max-md:*:flex-1">
      {reviewing && (
        <Button size="sm" disabled={act.isPending || !canApprove(app.questions, app.answers, edits)}
          onClick={() => run('approve', 'Approved: sending it now', approvalPayload(app.questions, app.answers, edits))}>
          <Check />Approve & send
        </Button>
      )}
      {app.status === 'needs_you' && (
        <Button size="sm" disabled={act.isPending} onClick={() => run('here', 'Running it now: watch the browser')}>
          <Play />I'm here: run it now
        </Button>
      )}
      {(app.status === 'failed' || app.status === 'cancelled') && (
        <Button size="sm" variant="outline" disabled={act.isPending || app.diagnosing} onClick={() => run('retry', 'Back in the queue')}>
          <RotateCcw />Retry
        </Button>
      )}
      {app.status === 'unsure' && (
        <>
          <ConfirmDialog trigger={<Button size="sm">Mark as sent</Button>} title="Mark it as sent?" confirm="Mark as sent"
            description="Do this once you've checked that the company got it (a confirmation email, or the site's own page)."
            onConfirm={() => run('mark-sent', 'Marked as sent')} />
          <ConfirmDialog trigger={<Button size="sm" variant="outline">Submit again</Button>} title="Submit it again?"
            confirm="Submit again" destructive
            description="Only when you're sure it wasn't sent: the form is filled and sent once more, with the browser shown."
            onConfirm={() => run('submit-again', 'Submitting again')} />
        </>
      )}
      {isSent(app.status) && (
        <MarkFailed key={id} onConfirm={(details) => run('mark-failed', 'Marked as failed', { details })} />
      )}
      {isActive(app.status) && app.status !== 'submitting' && (
        <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => run('cancel', 'Cancelled')}><X />Cancel</Button>
      )}
    </div>
  )

  return (
    <DetailDrawer open onClose={onClose} wide title={app ? app.job_title : 'Application'}
      description={app && (
        <span className="flex flex-wrap items-center gap-2">
          {app.company} · {siteLabel(app.recipe, recipes)}{app.dry_run && ' · dry run'}
          <Pill tone={statusTone(app.status)}>{STATUS_LABEL[app.status]}</Pill>
        </span>
      )}
      footer={phone && actions}>
      {app && (
        <div className="space-y-6">
          {(app.needs || app.error) && (
            <Alert variant={app.status === 'failed' ? 'destructive' : 'default'}>
              <AlertDescription>{app.needs || app.error}</AlertDescription>
            </Alert>
          )}

          {!phone && actions}
          {(app.status === 'needs_you' || app.status === 'unsure') && <ComputerNote />}

          {app.waiting_for === 'code' && (
            <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); run('input', 'Code sent', { code: code.trim() }) }}>
              <Input value={code} onChange={(e) => setCode(e.target.value)} placeholder="The code from the email" dir="ltr"
                autoComplete="one-time-code" autoCapitalize="off" className="h-8 w-56" />
              <Button size="sm" type="submit" disabled={!code.trim() || act.isPending}>Send code</Button>
            </form>
          )}

          {app.diagnosing ? (
            <Section title="Diagnosis">
              <p className="text-muted-foreground flex items-center gap-2 text-[13px]">
                <Loader2 className="size-4 animate-spin" />Claude is looking into why. If it finds a fix, Retry will use it.
              </p>
            </Section>
          ) : app.diagnosis && <Section title="Diagnosis"><DiagnosisDetails diagnosis={app.diagnosis} /></Section>}

          <Section title="Answers">
            {app.questions.length ? (
              <div>
                {app.questions.map((q) => {
                  const answer = answers.get(q.id)
                  return answer && (
                    <AnswerRow key={q.id} question={q} answer={answer} edit={edits[q.id]} editable={reviewing}
                      onChange={(edit) => setEdits((all) => ({ ...all, [q.id]: edit }))} />
                  )
                })}
              </div>
            ) : <p className="text-muted-foreground text-[13px]">The form hasn't been read yet.</p>}
          </Section>

          <Section title="Resume">
            {app.version_id ? (
              <a href={`/api/versions/${app.version_id}/download?format=pdf`} className="text-primary inline-flex items-center gap-1.5 text-[13px] hover:underline">
                <ExternalLink className="size-3.5" />The version this application sends (.pdf)
              </a>
            ) : (
              <p className="text-muted-foreground text-[13px]">
                {unbuilt ? 'No resume has been built for it yet.' : 'The saved version was deleted.'}
              </p>
            )}
          </Section>

          {shot && (
            <Section title="Screenshot">
              <div className="max-h-[32rem] overflow-y-auto rounded-md border max-md:max-h-none">
                <img src={`/api/applications/${id}/events/${shot.id}/shot`} alt={shot.message} className="w-full" />
              </div>
              <a href={`/api/applications/${id}/events/${shot.id}/shot`} target="_blank" rel="noreferrer"
                className="text-primary inline-flex items-center gap-1.5 text-xs hover:underline">
                <ExternalLink className="size-3" />Open full size
              </a>
            </Section>
          )}

          <Section title="Log">
            <ol className="space-y-1 text-[13px]">
              {app.events.map((e) => (
                <li key={e.id} className="flex gap-3">
                  <span className="text-muted-foreground w-32 shrink-0">{dateTime(e.at)}</span>
                  <span dir="auto">{e.message}</span>
                </li>
              ))}
            </ol>
          </Section>
        </div>
      )}
    </DetailDrawer>
  )
}
