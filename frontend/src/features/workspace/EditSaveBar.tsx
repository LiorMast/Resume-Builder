import { Loader2, Undo2 } from 'lucide-react'
import type { SlotDetail } from '@/api/types'
import { Button } from '@/components/ui/button'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Switch } from '@/components/ui/switch'

export type SaveTo = 'resume' | 'library' | 'replace'

interface Props {
  detail: SlotDetail
  save: SaveTo
  onSave: (s: SaveTo) => void
  verified: boolean
  onVerified: (v: boolean) => void
  canApply: boolean
  pending: boolean
  onApply: () => void
  onRevert: () => void
}

/** Where an edit is saved, and the Apply button. */
export function EditSaveBar({ detail: d, save, onSave, verified, onVerified, canApply, pending, onApply, onRevert }: Props) {
  return (
    <div className="space-y-3">
      <RadioGroup value={save} onValueChange={(v) => onSave(v as SaveTo)} className="gap-1.5">
        <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="resume" />Use it in this resume only</label>
        <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="library" />Also save it to the library as a new sentence</label>
        <label className={`flex items-start gap-2 text-[13px] ${d.target ? '' : 'opacity-50'}`}>
          <RadioGroupItem value="replace" disabled={!d.target} className="mt-0.5" />
          <span>
            Replace the original {d.target?.kind === 'fact' ? 'profile fact' : 'library sentence'}
            {d.target ? <span className="text-muted-foreground block text-xs" dir="auto">{d.target.text.slice(0, 110)}{d.target.text.length > 110 && '…'}</span>
              : <span className="text-muted-foreground block text-xs">This text didn't come from the library or the profile.</span>}
          </span>
        </label>
      </RadioGroup>
      {(save === 'library' || (save === 'replace' && d.target?.kind === 'part')) && (
        <label className="flex items-center gap-2 text-[13px]"><Switch checked={verified} onCheckedChange={onVerified} />Mark it verified (I vouch for it)</label>
      )}
      <div className="flex items-center gap-2">
        <Button onClick={onApply} disabled={!canApply || pending}>{pending && <Loader2 className="animate-spin" />}Apply</Button>
        <span className="text-muted-foreground text-xs">Ctrl+Enter</span>
        {d.edited && <Button variant="ghost" className="ml-auto" onClick={onRevert}><Undo2 />Back to the generated text</Button>}
      </div>
    </div>
  )
}
