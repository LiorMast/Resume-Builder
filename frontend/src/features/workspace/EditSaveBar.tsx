import { Loader2, Trash2, Undo2 } from 'lucide-react'
import type { SlotDetail } from '@/api/types'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { Button } from '@/components/ui/button'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Switch } from '@/components/ui/switch'
import { usePhone } from '@/lib/usePhone'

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
  /** For a phone, where the sheet has no button for it. */
  onRemove?: () => void
}

/** Where an edit is saved, and the Apply button; on a phone in two short lines, to leave the room to the text. */
export function EditSaveBar({ detail: d, save, onSave, verified, onVerified, canApply, pending, onApply, onRevert, onRemove }: Props) {
  const phone = usePhone()
  const original = d.target?.kind === 'fact' ? 'profile fact' : 'library sentence'
  return (
    <div className="space-y-3 max-md:space-y-2">
      {phone ? (
        <ChoiceSelect label="Where to save it" value={save} onChange={(v) => onSave(v as SaveTo)} options={{
          resume: 'Use it in this resume only', library: 'Also save it to the library', ...(d.target && { replace: `Replace the original ${original}` }),
        }} />
      ) : <RadioGroup value={save} onValueChange={(v) => onSave(v as SaveTo)} className="gap-1.5">
        <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="resume" />Use it in this resume only</label>
        <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="library" />Also save it to the library as a new sentence</label>
        <label className={`flex items-start gap-2 text-[13px] ${d.target ? '' : 'opacity-50'}`}>
          <RadioGroupItem value="replace" disabled={!d.target} className="mt-0.5" />
          <span>
            Replace the original {original}
            {d.target ? <span className="text-muted-foreground block text-xs" dir="auto">{d.target.text.slice(0, 110)}{d.target.text.length > 110 && '…'}</span>
              : <span className="text-muted-foreground block text-xs">This text didn't come from the library or the profile.</span>}
          </span>
        </label>
      </RadioGroup>}
      {(save === 'library' || (save === 'replace' && d.target?.kind === 'part')) && (
        <label className="flex items-center gap-2 text-[13px]"><Switch checked={verified} onCheckedChange={onVerified} />Mark it verified (I vouch for it)</label>
      )}
      <div className="flex items-center gap-2">
        <Button className="max-md:order-last max-md:flex-1" onClick={onApply} disabled={!canApply || pending}>{pending && <Loader2 className="animate-spin" />}Apply</Button>
        {phone ? onRemove && <Button variant="ghost" onClick={onRemove}><Trash2 />Remove</Button> : <span className="text-muted-foreground text-xs">Ctrl+Enter</span>}
        {d.edited && <Button variant="ghost" className="md:ml-auto" onClick={onRevert}><Undo2 />{phone ? 'Undo edits' : 'Back to the generated text'}</Button>}
      </div>
    </div>
  )
}
