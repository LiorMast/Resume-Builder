import type { Answer, Question } from '@/api/types'
import { Pill } from '@/components/Pill'
import { Segmented } from '@/components/Segmented'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { defaultSave, isNew, PROVENANCE_LABEL, provenanceTone } from '@/lib/apply'

export interface AnswerEdit { value: string | string[]; save?: 'bank' | 'job' }

const SAVE_LABELS = { bank: 'Save to bank', job: 'This job only' } as const

interface Props {
  question: Question
  answer: Answer
  edit?: AnswerEdit
  /** Answers can be changed only while the application waits for your review. */
  editable: boolean
  onChange: (edit: AnswerEdit) => void
}

/** One question of the form with its answer: where the answer came from, an editor that fits the question, and for a
 * new answer whether the bank keeps it. */
export function AnswerRow({ question: q, answer, edit, editable, onChange }: Props) {
  const value = edit?.value ?? answer.value
  const text = Array.isArray(value) ? value.join(', ') : value
  const fresh = isNew(answer) || edit !== undefined
  const set = (v: string | string[]) => onChange({ ...edit, value: v })

  let editor: React.ReactNode
  if (q.kind === 'file') editor = <p className="text-[13px]">{value === '{{resume}}' ? 'The resume of this job' : text || '—'}</p>
  else if (!editable) editor = <p className="text-[13px] whitespace-pre-wrap" dir="auto">{text || <span className="text-muted-foreground">—</span>}</p>
  else if (q.kind === 'long_text') editor = <Textarea value={text} rows={4} dir="auto" className="bg-card" onChange={(e) => set(e.target.value)} />
  else if (q.kind === 'yes_no' || q.kind === 'checkbox') {
    const options = q.kind === 'yes_no' && q.options.length === 2 ? q.options : ['Yes', 'No']
    editor = <div className="flex"><Segmented label={q.label} value={text} options={options} onChange={set} /></div>
  } else if (q.kind === 'multi_choice' && q.options.length) {
    const chosen = Array.isArray(value) ? value : value ? [value] : []
    editor = (
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {q.options.map((o) => (
          <label key={o} className="flex items-center gap-1.5 text-[13px]">
            <input type="checkbox" checked={chosen.includes(o)}
              onChange={(e) => set(e.target.checked ? [...chosen, o] : chosen.filter((c) => c !== o))} />{o}
          </label>
        ))}
      </div>
    )
  } else if (q.options.length) {
    editor = (
      <select aria-label={q.label} value={text} onChange={(e) => set(e.target.value)} className="bg-card h-8 w-full rounded-md border px-2 text-[13px]">
        <option value="">Choose…</option>
        {q.options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    )
  } else editor = <Input value={text} dir="auto" className="h-8" onChange={(e) => set(e.target.value)} />

  return (
    <div className="space-y-1.5 border-b py-3 last:border-0">
      <div className="flex items-start justify-between gap-3">
        <span className="text-[13px] font-medium" dir="auto">{q.label}{q.required && <span className="text-bad"> *</span>}</span>
        <Pill tone={provenanceTone(answer)}>{PROVENANCE_LABEL[answer.source]}</Pill>
      </div>
      {editor}
      {editable && fresh && q.kind !== 'file' && (
        <div className="text-muted-foreground flex items-center justify-end gap-2 text-xs">
          Keep this answer:
          <Segmented label="Where to keep this answer" value={SAVE_LABELS[edit?.save ?? defaultSave(q)]}
            options={Object.values(SAVE_LABELS)}
            onChange={(label) => onChange({ value, save: label === SAVE_LABELS.bank ? 'bank' : 'job' })} />
        </div>
      )}
    </div>
  )
}
