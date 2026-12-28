import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useFieldBank } from '@/api/hooks'
import type { BankField, QuestionKind } from '@/api/types'
import { DataTable, RowDetails, type Column } from '@/components/DataTable'
import { DetailDrawer } from '@/components/DetailDrawer'
import { Pill } from '@/components/Pill'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { addField, canDelete, KIND_LABEL } from '@/lib/apply'
import { usePhone } from '@/lib/usePhone'

const SPECIAL_VALUE: Record<string, string> = {
  resume: 'The resume of the job, as a file',
  cover_letter: 'Drafted by the AI when a form requires one',
}

/** The field bank: what forms are filled with. Edits stay local until Save changes sends the whole list. On a phone the
 *  list only shows the fields, and tapping one opens it. */
export function FieldBankTab() {
  const qc = useQueryClient()
  const { data } = useFieldBank()
  const [draft, setDraft] = useState<BankField[] | null>(null)
  const [missingOnly, setMissingOnly] = useState(false)
  const [newLabel, setNewLabel] = useState('')
  const [openKey, setOpenKey] = useState<string | null>(null)
  const phone = usePhone()
  const [newKind, setNewKind] = useState<QuestionKind>('text')

  const saved = data?.fields ?? []
  const fields = draft ?? saved
  const changed = draft !== null && JSON.stringify(draft) !== JSON.stringify(saved)
  // Filter on what was saved, so a row doesn't vanish while its value is typed; new rows always show.
  const missing = new Set(saved.filter((f) => f.missing).map((f) => f.key))
  const savedKeys = new Set(saved.map((f) => f.key))
  const shown = missingOnly ? fields.filter((f) => missing.has(f.key) || !savedKeys.has(f.key)) : fields

  const update = (key: string, patch: Partial<BankField>) => setDraft(fields.map((f) => (f.key === key ? { ...f, ...patch } : f)))
  const save = useMutation({
    mutationFn: () => api<{ fields: BankField[] }>('/field-bank', { method: 'PUT', json: { fields } }),
    onSuccess: (r) => { qc.setQueryData(keys.fieldBank, r); setDraft(null); setOpenKey(null); toast.success('Field bank saved') },
    onError: toastError,
  })
  const add = () => {
    if (!newLabel.trim()) return
    setDraft(addField(fields, newLabel, newKind))
    setNewLabel('')
  }

  const aliases = (f: BankField) => f.aliases.length > 0 && (
    <div className="flex flex-wrap gap-1 max-md:gap-1.5">
      {f.aliases.map((a) => (
        <span key={a} className="bg-card ring-border inline-flex items-center gap-0.5 rounded-md py-0.5 pr-0.5 pl-1.5 text-xs ring-1 ring-inset" dir="auto">
          {a}
          <button type="button" aria-label={`Remove “${a}”`} className="text-muted-foreground hover:text-foreground rounded p-0.5 max-md:p-2"
            onClick={() => update(f.key, { aliases: f.aliases.filter((x) => x !== a) })}><X className="size-3" /></button>
        </span>
      ))}
    </div>
  )

  const remove = (f: BankField) => canDelete(f) && (
    <Button size="icon" variant="ghost" className="size-7" aria-label={`Delete ${f.label}`}
      onClick={() => setDraft(fields.filter((x) => x.key !== f.key))}><Trash2 className="size-3.5" /></Button>
  )

  const details: Column<BankField>[] = [
    {
      header: 'Value',
      cell: (f) => {
        if (f.key in SPECIAL_VALUE) return <p className="text-muted-foreground text-[13px]">{SPECIAL_VALUE[f.key]}</p>
        if (f.source.startsWith('profile:')) {
          return (
            <div className="flex items-center gap-2 text-[13px]">
              <span dir="auto">{f.resolved || <span className="text-muted-foreground">Not in your profile</span>}</span>
              <Link to="/profile"><Pill tone="edit">From profile</Pill></Link>
            </div>
          )
        }
        const set = (value: string) => update(f.key, { value, confirmed: true })
        return f.kind === 'long_text'
          ? <Textarea aria-label={f.label} value={f.value} rows={2} dir="auto" className="bg-card" onChange={(e) => set(e.target.value)} />
          : <Input aria-label={f.label} value={f.value} dir="auto" className="bg-card h-8" placeholder={missing.has(f.key) ? 'Missing' : ''}
              onChange={(e) => set(e.target.value)} />
      },
    },
    { header: 'Kind', className: 'w-24', cell: (f) => <span className="text-muted-foreground text-[13px]">{KIND_LABEL[f.kind]}</span> },
    {
      header: 'Sensitive',
      className: 'w-20',
      cell: (f) => <Switch aria-label={`${f.label} is sensitive`} checked={f.sensitive} onCheckedChange={(sensitive) => update(f.key, { sensitive })} />,
    },
    {
      header: 'Confirmed',
      className: 'w-28',
      cell: (f) => {
        if (f.confirmed) return <span className="text-muted-foreground text-xs">Yes</span>
        if (f.source === 'own' && !f.value) return null  // nothing to confirm yet
        return <Button size="sm" variant="outline" className="h-7" onClick={() => update(f.key, { confirmed: true })}>Confirm</Button>
      },
    },
  ]
  const columns: Column<BankField>[] = [
    {
      header: 'Field',
      className: 'w-[30%]',
      cell: (f) => <div className="space-y-1.5"><p className="text-[13px] font-medium" dir="auto">{f.label}</p>{aliases(f)}</div>,
    },
    ...details,
    { header: '', className: 'w-10', cell: remove },
  ]
  const saveButton = <Button size="sm" disabled={!changed || save.isPending} onClick={() => save.mutate()}>Save changes</Button>
  const opened = phone && fields.find((f) => f.key === openKey)

  return (
    <div className="space-y-3">
      <p className="text-muted-foreground max-w-3xl text-[13px]">
        What forms are filled with. A field is used without asking only once it is checked: confirm a default, or type
        its value. Sensitive values are never sent to the AI.
      </p>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-[13px]">
          <Checkbox checked={missingOnly} onCheckedChange={(c) => setMissingOnly(c === true)} />
          Missing only ({missing.size})
        </label>
        {saveButton}
      </div>
      <DataTable rows={shown} columns={columns} rowKey={(f) => f.key} onRowClick={phone ? (f) => setOpenKey(f.key) : undefined}
        card={(f) => (
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0"><p className="font-medium" dir="auto">{f.label}</p>
              <p className="text-muted-foreground truncate text-[13px]" dir="auto">{SPECIAL_VALUE[f.key] ?? (f.resolved || f.value || 'No value')}</p></div>
            {missing.has(f.key) ? <Pill tone="warn">Missing</Pill> : !f.confirmed && f.value && <Pill tone="warn">To confirm</Pill>}
          </div>
        )}
        empty={missingOnly ? 'Every field has a value.' : 'The field bank is loading.'} />
      <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); add() }}>
        <Input value={newLabel} onChange={(e) => setNewLabel(e.target.value)} placeholder="A new field's label, e.g. Notice period"
          aria-label="New field label" dir="auto" className="bg-card h-8 max-w-xs" />
        <select aria-label="New field kind" value={newKind} onChange={(e) => setNewKind(e.target.value as QuestionKind)}
          className="bg-card h-8 rounded-md border px-2 text-[13px]">
          {Object.entries(KIND_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        <Button size="sm" variant="outline" type="submit" disabled={!newLabel.trim()}><Plus />Add a field</Button>
      </form>
      <DetailDrawer open={!!opened} onClose={() => setOpenKey(null)} title={opened ? opened.label : ''} footer={opened && <div className="flex justify-between">{saveButton}{remove(opened)}</div>}>
        {opened && <RowDetails row={opened} columns={[...details, { header: 'Also called', cell: aliases }]} className="gap-y-4" />}
      </DetailDrawer>
    </div>
  )
}
