import { Copy } from 'lucide-react'
import { toast } from 'sonner'
import type { Diagnosis } from '@/api/types'
import { Pill } from '@/components/Pill'
import { Button } from '@/components/ui/button'
import { FIX_LABEL, STATUS_LABEL, statusTone } from '@/lib/apply'

/** What a failed application's self-repair found: the cause, each try and how it ended, the change that would fix the
 * recipe for good, and the folder with the whole report. */
export function DiagnosisDetails({ diagnosis: d }: { diagnosis: Diagnosis }) {
  return (
    <div className="space-y-3 text-[13px]">
      {d.cause && <p dir="auto">{d.cause}</p>}
      {d.note && <p dir="auto" className="text-muted-foreground">{d.note}</p>}
      {d.tries.length > 0 && (
        <ol className="space-y-2">
          {d.tries.map((t, i) => (
            <li key={i} className="space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{i + 1}. {FIX_LABEL[t.kind]}</span>
                {t.result === 'refused' ? <Pill tone="muted">Refused</Pill>
                  : t.result === 'ready' ? <Pill tone="edit">For Retry</Pill>
                  : <Pill tone={statusTone(t.result)}>{STATUS_LABEL[t.result]}</Pill>}
              </div>
              <p dir="auto">{t.what}</p>
              {t.message && <p dir="auto" className="text-muted-foreground">{t.message}</p>}
            </li>
          ))}
        </ol>
      )}
      {d.permanent_fix && (
        <div>
          <p className="font-medium">Suggested permanent fix</p>
          <p dir="auto" className="whitespace-pre-wrap">{d.permanent_fix}</p>
        </div>
      )}
      <div className="flex items-center gap-2">
        <code dir="ltr" className="bg-muted min-w-0 rounded px-1.5 py-0.5 text-xs break-all">{d.folder}</code>
        <Button size="xs" variant="ghost" onClick={() => navigator.clipboard.writeText(d.folder).then(() => toast.success('Copied'))}>
          <Copy />Copy path
        </Button>
      </div>
    </div>
  )
}
