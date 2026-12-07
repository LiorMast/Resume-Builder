import { useMutation, useQueryClient } from '@tanstack/react-query'
import { SlidersHorizontal } from 'lucide-react'
import { api } from '@/api/client'
import { keys, toastError, useJobChange } from '@/api/hooks'
import type { JobView, Options } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { toast } from 'sonner'
import { OPTION_NUMBERS, type OptionNumber } from '@/lib/labels'


// Lengths apply to any resume, a saved version's too; the rest shape how it is generated.
const isLength = (n: OptionNumber) => n.key === 'page_goal' || n.key === 'shorten_over'
const GENERATION = OPTION_NUMBERS.filter((n) => !isLength(n))
const LENGTHS = OPTION_NUMBERS.filter(isLength)

/** A number saved when the field loses focus. */
function NumberField({ field, value, onSave }: { field: OptionNumber; value: number; onSave: (v: number) => void }) {
  return (
    <label className="flex items-center justify-between gap-3">
      <span className="text-[13px]">{field.label}</span>
      <Input type="number" min={field.min} max={field.max} step={field.step} defaultValue={value} key={value} className="h-8 w-20"
        onBlur={(e) => Number(e.target.value) !== value && onSave(Number(e.target.value))} />
    </label>
  )
}

/** How the resume is generated for this job, its length goal, and "make these my defaults". */
export function OptionsPopover({ view }: { view: JobView }) {
  const change = useJobChange(view.job.id)
  const qc = useQueryClient()
  const o = view.options
  const set = (next: Partial<Options>) => change.mutate(() => api<JobView>(`/jobs/${view.job.id}`, { method: 'PATCH', json: { options: { ...o, ...next } } }))
  const saveDefaults = useMutation({
    mutationFn: () => api('/settings', { method: 'PUT', json: { generate_defaults: o } }),
    onSuccess: () => { toast.success('Saved as your defaults'); qc.invalidateQueries({ queryKey: keys.settings }) },
    onError: toastError,
  })
  const disabled = !!view.job.base_version_id
  return (
    <Popover>
      <PopoverTrigger asChild><Button variant="outline" size="sm" className="bg-card"><SlidersHorizontal />Options</Button></PopoverTrigger>
      <PopoverContent className="w-72 space-y-4" align="end">
        {disabled && <p className="text-muted-foreground text-[13px]">This resume started from a saved version, so these options don't apply.</p>}
        <fieldset disabled={disabled} className="space-y-4 disabled:opacity-50">
          <div>
            <p className="mb-1.5 text-[13px] font-medium">Also use sentences that are</p>
            {(['unconfirmed', 'unreviewed'] as const).map((s) => (
              <label key={s} className="flex items-center gap-2 py-0.5">
                <Checkbox checked={o.allow.includes(s)}
                  onCheckedChange={(c) => set({ allow: c ? [...o.allow, s] : o.allow.filter((x) => x !== s) })} />{s}
              </label>
            ))}
            <p className="text-muted-foreground mt-1 text-xs">They're tagged on the resume so you can check them before sending.</p>
          </div>
          {GENERATION.map((n) => <NumberField key={n.key} field={n} value={o[n.key]} onSave={(v) => set({ [n.key]: v })} />)}
        </fieldset>
        {LENGTHS.map((n) => <NumberField key={n.key} field={n} value={o[n.key]} onSave={(v) => set({ [n.key]: v })} />)}
        <Button variant="outline" size="sm" className="w-full" onClick={() => saveDefaults.mutate()}>Make these my defaults</Button>
      </PopoverContent>
    </Popover>
  )
}
