import { X } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { Flyout } from '@/components/Flyout'
import { InlineEdit } from '@/components/InlineEdit'
import { cn } from '@/lib/utils'

export interface PillItem {
  key: string
  label: string
  /** Extra classes for the pill (its tone). */
  className?: string
  /** Hover text. */
  title?: string
}

interface Props {
  title: string
  items: PillItem[]
  /** Add a pill with this label; a returned string is why it can't be added. */
  onAdd: (label: string) => string | void
  onRemove: (key: string) => void
  /** What clicking a pill opens; `close` shuts it. */
  renderEditor: (key: string, close: () => void) => React.ReactNode
  /** Makes the title editable. */
  onRename?: (title: string) => void
  /** Buttons at the right of the header. */
  actions?: React.ReactNode
  addPlaceholder: string
  /** How many items there are in all, when `items` is filtered. */
  total?: number
}

/** A titled card of pills: click one to edit it, × removes it, and the field at the end adds one. */
export function PillPanel({ title, items, onAdd, onRemove, renderEditor, onRename, actions, addPlaceholder, total }: Props) {
  const [draft, setDraft] = useState('')
  const add = () => {
    const label = draft.trim()
    if (!label) return
    const error = onAdd(label)
    if (error) toast.error(error)
    else setDraft('')
  }
  return (
    <section className="bg-card rounded-lg border" aria-label={title}>
      <header className="flex items-center gap-2 border-b px-3 py-2">
        <h3 className="min-w-0 flex-1 text-[13.5px] font-semibold">
          {onRename ? <InlineEdit value={title} onSave={onRename} placeholder="Category name" required /> : title}
        </h3>
        <span className="text-muted-foreground text-xs tabular-nums">{total !== undefined && total !== items.length ? `${items.length} of ${total}` : items.length}</span>
        {actions}
      </header>
      <div className="flex flex-wrap items-center gap-1.5 p-3">
        {items.map((item) => <Pill key={item.key} item={item} onRemove={() => onRemove(item.key)} editor={renderEditor} />)}
        <input value={draft} enterKeyHint="done" onChange={(e) => setDraft(e.target.value)} placeholder={addPlaceholder} aria-label={`${addPlaceholder} (${title})`} dir="auto"
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add() } if (e.key === 'Escape') setDraft('') }}
          className="placeholder:text-muted-foreground focus:ring-ring/50 h-7 w-32 rounded-full border border-dashed bg-transparent px-3 text-xs outline-none focus:w-44 focus:border-solid focus:ring-2 max-md:h-8 max-md:text-base" />
      </div>
    </section>
  )
}

function Pill({ item, onRemove, editor }: { item: PillItem; onRemove: () => void; editor: Props['renderEditor'] }) {
  const [open, setOpen] = useState(false)
  return (
    <span className={cn('group ring-border inline-flex h-7 items-center rounded-full text-xs ring-1 ring-inset max-md:h-8 max-md:text-[13px]', item.className)}>
      <Flyout open={open} onOpenChange={setOpen} title={item.label} align="start" className="w-80" trigger={
        <button type="button" title={item.title} dir="auto" className="hover:bg-accent/60 h-full rounded-full py-0.5 pr-1.5 pl-3 focus-visible:outline-2">
          {item.label}
        </button>
      }>
        <div className="space-y-3">{editor(item.key, () => setOpen(false))}</div>
      </Flyout>
      <button type="button" aria-label={`Remove ${item.label}`} onClick={onRemove}
        className="text-muted-foreground hover:bg-bad/15 hover:text-bad mr-1 grid size-5 place-items-center rounded-full opacity-40 group-hover:opacity-100 focus-visible:opacity-100 max-md:size-7">
        <X className="size-3" />
      </button>
    </span>
  )
}
