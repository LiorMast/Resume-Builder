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

const NUMBERS: { key: 'max_bullets' | 'max_projects' | 'per_cat'; label: string; min: number; max: number }[] = [
  { key: 'max_bullets', label: 'Bullets per job', min: 1, max: 10 },
  { key: 'max_projects', label: 'Projects', min: 1, max: 20 },
  { key: 'per_cat', label: 'Skills per category', min: 2, max: 30 },
]

/** How the resume is generated for this job, and "make these my defaults". */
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
          {NUMBERS.map((n) => (
            <label key={n.key} className="flex items-center justify-between gap-3">
              <span className="text-[13px]">{n.label}</span>
              <Input type="number" min={n.min} max={n.max} defaultValue={o[n.key]} key={o[n.key]} className="h-8 w-20"
                onBlur={(e) => Number(e.target.value) !== o[n.key] && set({ [n.key]: Number(e.target.value) })} />
            </label>
          ))}
        </fieldset>
        <Button variant="outline" size="sm" className="w-full" onClick={() => saveDefaults.mutate()}>Make these my defaults</Button>
      </PopoverContent>
    </Popover>
  )
}
