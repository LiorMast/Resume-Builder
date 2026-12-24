import { useState } from 'react'
import { Slider } from '@/components/ui/slider'
import { cn } from '@/lib/utils'

interface Props {
  label: string
  value: number
  min?: number
  max: number
  step?: number
  /** Written after the number, such as px. */
  unit?: string
  /** Called once the thumb is let go; with `live`, for every step on the way too. */
  onChange: (value: number) => void
  live?: boolean
  /** Classes for the label (its width, so that sliders under each other line up). */
  labelClass?: string
}

/** A number on a slider, with its label and the number beside it. */
export function SliderField({ label, value, min = 0, max, step = 1, unit = '', onChange, live, labelClass = 'w-52' }: Props) {
  const [dragged, setDragged] = useState<number | null>(null)
  const shown = dragged ?? value
  return (
    <div className="flex items-center gap-3">
      <span className={cn('shrink-0', labelClass)}>{label}</span>
      <Slider aria-label={label} className="max-w-60" min={min} max={max} step={step} value={[shown]}
        onValueChange={([v]) => (live ? onChange(v) : setDragged(v))}
        onValueCommit={([v]) => { if (!live) { setDragged(null); onChange(v) } }} />
      <span className={cn('shrink-0 text-right font-medium tabular-nums', unit || step < 1 ? 'w-12' : 'w-5')}>{shown}{unit}</span>
    </div>
  )
}
