import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowRight, Loader2, Plus } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import { useJobChange } from '@/api/hooks'
import type { JobView, ProfileEntry, ProfileFact } from '@/api/types'
import { KeywordChips } from '@/components/KeywordChips'
import { StatusBadge } from '@/components/StatusBadge'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { SECTIONS } from '@/lib/profileSections'
import { toast } from 'sonner'

interface Props {
  view: JobView
  /** The button that opens it. */
  trigger: React.ReactNode
  /** Only this entry's facts; without it, the whole profile. */
  entity?: string
  /** Leads to the library's sentences instead, from a link at the bottom. */
  onLibrary?: () => void
}

/** Every word typed is somewhere in the item's text, in any order. */
const hasWords = (_value: string, search: string, keywords: string[] = []) => {
  const text = keywords.join(' ').toLowerCase()
  return search.toLowerCase().split(/\s+/).every((w) => text.includes(w)) ? 1 : 0
}

/** How many facts "all its facts" would add: the verified ones no bullet of the resume says yet. */
const lacking = (e: ProfileEntry) => e.facts.filter((f) => f.status === 'verified' && !f.in_resume && !f.covered).length

/** Pick facts, or whole entries that were left out, from the profile and add them to this resume. */
export function ProfilePopover({ trigger, onLibrary, ...list }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent className="w-[min(28rem,calc(100vw-2rem))] p-0" align="start">
        <EntryList {...list} />
        {onLibrary && (
          <button type="button" onClick={() => { setOpen(false); onLibrary() }}
            className="text-muted-foreground hover:text-foreground flex w-full items-center gap-1 border-t px-3 py-2 text-left text-xs">
            More sentences in the Library<ArrowRight className="size-3" />
          </button>
        )}
      </PopoverContent>
    </Popover>
  )
}

function EntryList({ view, entity }: Pick<Props, 'view' | 'entity'>) {
  const jobId = view.job.id
  const { data, error } = useQuery({
    queryKey: ['job-profile-entries', jobId, view.job.updated_at],
    queryFn: () => api<ProfileEntry[]>(`/jobs/${jobId}/profile-entries`),
    placeholderData: keepPreviousData,
    staleTime: 0, // the profile may have been edited since
  })
  const change = useJobChange(jobId)
  const add = (path: string, json: object, message: string) => {
    if (!change.isPending) change.mutate(() => api<JobView>(`/jobs/${jobId}/${path}`, { json }), { onSuccess: () => toast.success(message) })
  }

  if (error) return <p className="text-bad p-3 text-[13px]">{error.message}</p>
  if (!data) return <p className="text-muted-foreground flex items-center gap-2 p-3 text-[13px]"><Loader2 className="size-4 animate-spin" />Loading…</p>
  const entries = entity ? data.filter((e) => e.entity === entity) : data
  return (
    <Command filter={hasWords}>
      <CommandInput placeholder={entity ? 'Search these facts' : 'Search your profile'} />
      <CommandList className="max-h-[min(24rem,50vh)]">
        <CommandEmpty>{entries.some((e) => e.facts.length) ? 'No match.' : 'Your profile has no facts here.'}</CommandEmpty>
        {entries.map((e) => (
          <CommandGroup key={e.entity} heading={entity ? undefined : [e.title, e.dates].filter(Boolean).join(' · ')}>
            {!e.in_resume && (
              <CommandItem value={e.entity} keywords={[e.title]} onSelect={() => add('entries', { entity: e.entity }, `Added ${e.title}`)}>
                <Plus />Add this {SECTIONS[e.kind].singular} with its best facts
              </CommandItem>
            )}
            {lacking(e) > 1 && (
              <CommandItem value={`${e.entity} all`} keywords={[e.title]} onSelect={() => add('entries', { entity: e.entity, all_facts: true }, `Added all facts of ${e.title}`)}>
                <Plus />{e.in_resume ? `Add its other ${lacking(e)} facts` : `Add this ${SECTIONS[e.kind].singular} with all its facts`}
              </CommandItem>
            )}
            {e.facts.map((f) => (
              <FactItem key={f.id} fact={f} entry={e.title} onAdd={() => add('bullets', { fact_id: f.id }, `Added to ${e.title}`)} />
            ))}
          </CommandGroup>
        ))}
      </CommandList>
    </Command>
  )
}

function FactItem({ fact: f, entry, onAdd }: { fact: ProfileFact; entry: string; onAdd: () => void }) {
  return (
    <CommandItem value={f.id} keywords={[f.text, entry]} disabled={f.in_resume} onSelect={onAdd} className="items-start gap-3">
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-[13px] leading-snug" dir="auto">{f.text}</p>
        <div className="flex flex-wrap items-center gap-1.5 empty:hidden">
          {f.status !== 'verified' && <StatusBadge status={f.status} />}
          <KeywordChips keywords={f.matched} />
          {f.covered && !f.in_resume && <span className="text-muted-foreground text-xs">Another bullet says this</span>}
        </div>
      </div>
      <span className="text-muted-foreground flex shrink-0 items-center gap-1 text-xs">
        {f.in_resume ? 'On the resume' : <><Plus className="size-3" />Add</>}
      </span>
    </CommandItem>
  )
}
