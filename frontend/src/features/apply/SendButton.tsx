import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, Send } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useApplication, useApplySettings } from '@/api/hooks'
import type { ApplicationStatus, ApplicationSummary, ApplyMode } from '@/api/types'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { ApplicationChip } from '@/features/apply/ApplicationChip'
import { isActive, isSent } from '@/lib/apply'

const MODES: { mode: ApplyMode; label: string; hint: string }[] = [
  { mode: 'auto', label: 'Automatic', hint: 'sends unless something is new' },
  { mode: 'review', label: 'Review first', hint: 'stops before sending' },
]

interface Options { mode?: ApplyMode; dry_run?: boolean }

interface Props {
  jobId: number
  /** The slots shown in their short version, as the downloads take them. */
  short: string[]
  /** The job's newest application. */
  application: { id: number; status: ApplicationStatus } | null
  /** Runs before sending (saving what is previewed); nothing is sent if it fails. */
  beforeSend?: () => Promise<unknown>
}

/** Send application: saves the resume shown now and queues its application. While one is under way (or sent), its
 * status chip stands in its place, kept up to date. */
export function SendButton({ jobId, short, application, beforeSend }: Props) {
  const qc = useQueryClient()
  const { data: settings } = useApplySettings()
  const live = useApplication(application && isActive(application.status) ? application.id : null)
  const current = application && { id: application.id, status: live.data?.status ?? application.status }

  const send = useMutation({
    mutationFn: (opts: Options) => api<ApplicationSummary>(`/jobs/${jobId}/apply`, { json: { short, ...opts } }),
    onSuccess: (_, opts) => {
      for (const key of [keys.jobs, keys.job(jobId), keys.applications, keys.versions]) qc.invalidateQueries({ queryKey: key })
      toast.success(opts.dry_run ? 'Dry run started: follow it on Applications' : 'Sending: follow it on Applications')
    },
    onError: toastError,
  })

  const start = async (opts: Options) => {
    try { await beforeSend?.() } catch { return }  // the failed save already showed why
    send.mutate(opts)
  }

  if (current && (isActive(current.status) || isSent(current.status))) return <ApplicationChip application={current} />
  return (
    <div className="flex items-center gap-1.5">
      {current && <ApplicationChip application={current} />}
      <div className="flex">
        <Button size="sm" className="rounded-r-none" disabled={send.isPending} onClick={() => start({})}>
          <Send />Send application
        </Button>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="sm" className="rounded-l-none border-l border-l-white/25 px-1.5" disabled={send.isPending}
              aria-label="More ways to send"><ChevronDown /></Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            {MODES.map((m) => (
              <DropdownMenuItem key={m.mode} onSelect={() => start({ mode: m.mode })}>
                <span>{m.label}<span className="text-muted-foreground">: {m.hint}</span></span>
                {settings?.mode === m.mode && <span className="text-muted-foreground ml-auto text-xs">default</span>}
              </DropdownMenuItem>
            ))}
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => start({ dry_run: true })}>Dry run (fill, don't send)</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  )
}
