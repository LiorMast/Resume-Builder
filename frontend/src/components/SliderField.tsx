import { useState } from 'react'
import { Slider } from '@/components/ui/slider'

interface Props {
  label: string
  value: number
  max: number
  /** Called once the thumb is let go, not for every step on the way. */
  onChange: (value: number) => void
}

/** A whole number from 0 to `max` on a slider, with its label and the number beside it. */
export function SliderField({ label, value, max, onChange }: Props) {
  const [dragged, setDragged] = useState<number | null>(null)
  const shown = dragged ?? value
  return (
    <div className="flex items-center gap-3">
      <span className="w-52 shrink-0">{label}</span>
      <Slider aria-label={label} className="max-w-60" max={max} value={[shown]} onValueChange={([v]) => setDragged(v)}
        onValueCommit={([v]) => { setDragged(null); onChange(v) }} />
      <span className="w-5 text-right font-medium tabular-nums">{shown}</span>
    </div>
  )
}
