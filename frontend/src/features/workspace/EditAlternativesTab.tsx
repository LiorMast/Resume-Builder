import type { Candidate, SlotDetail } from '@/api/types'
import { PartCard } from '@/components/PartCard'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Switch } from '@/components/ui/switch'

interface Props {
  detail: SlotDetail
  wide: boolean
  onWide: (wide: boolean) => void
  isSummary: boolean
  onTake: (c: Candidate) => void
}

/** Other sentences from the library that could stand in for this one. */
export function EditAlternativesTab({ detail: d, wide, onWide, isSummary, onTake }: Props) {
  const use = (c: Candidate) => <Button size="xs" variant="outline" onClick={() => onTake(c)}>Use</Button>
  return (
    <div className="space-y-2">
      <label className="text-muted-foreground flex items-center justify-end gap-1.5 text-xs"><Switch checked={wide} onCheckedChange={onWide} className="scale-75" />include unconfirmed</label>
      {d.same.length === 0 && <p className="text-muted-foreground text-[13px]">No other sentence with an allowed status covers this {isSummary ? 'section' : 'entry'}.</p>}
      {d.same.map((c) => <PartCard key={c.source} {...c} action={use(c)} />)}
      {d.other.length > 0 && (
        <Collapsible>
          <CollapsibleTrigger className="text-primary text-[13px] hover:underline">From other jobs ({d.other.length}): for wording only</CollapsibleTrigger>
          <CollapsibleContent className="mt-2 space-y-2">
            <p className="text-muted-foreground text-xs">These claims belong to other employers. Borrow the phrasing, not the facts.</p>
            {d.other.map((c) => <PartCard key={c.source} {...c} meta={c.entity} action={use(c)} />)}
          </CollapsibleContent>
        </Collapsible>
      )}
    </div>
  )
}
