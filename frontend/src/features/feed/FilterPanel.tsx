import type { Facets, FeedSearch, ListFacet } from '@/api/types'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { FacetSelect } from '@/components/FilterBar'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { activeChips, clearedFacets, facetOptions, STATED_BY_POSTING } from '@/lib/feed'
import { FACET_LABELS, FACET_TITLES, WINDOW_LABELS } from '@/lib/labels'
import { PresetsMenu } from './PresetsMenu'
import { SearchAssistant } from './SearchAssistant'
import type { FeedView } from './useFeedView'

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <p className="text-muted-foreground text-xs">{title}</p>
      {children}
    </div>
  )
}

const years = (v: string) => (v === '' ? null : Math.max(0, Math.min(50, Math.round(Number(v)))))

/** The facet panel: each choice shows how many jobs it would show given the other filters. */
export function FilterPanel({ view, answer }: { view: FeedView; answer?: FeedSearch }) {
  const f = view.facets
  const set = (patch: Partial<Facets>) => view.setFacets({ ...f, ...patch })

  const facet = (name: ListFacet) => {
    const counts = answer?.counts[name] ?? {}
    const options = facetOptions(name, counts, f[name])
    const unstated = STATED_BY_POSTING.includes(name) ? counts[''] ?? 0 : 0
    return (
      <div key={name}>
        <FacetSelect label={FACET_TITLES[name]} selected={f[name]} onChange={(v) => set({ [name]: v })} className="w-full justify-between"
          options={options.map((v) => ({ value: v, label: FACET_LABELS[name]?.[v] ?? v, count: counts[v] ?? 0 }))} />
        {unstated > 0 && f[name].length > 0 && <p className="text-muted-foreground mt-0.5 text-xs">{unstated} jobs don't say</p>}
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Filters</h2>
        {activeChips(f).length > 0 && (
          <Button size="xs" variant="ghost" onClick={() => view.setFacets(clearedFacets(f), true)}>Clear all</Button>
        )}
      </div>
      <SearchAssistant view={view} />
      <PresetsMenu view={view} />
      <ChoiceSelect label="Posted" showLabel value={f.window} options={WINDOW_LABELS} onChange={(window) => set({ window })} />
      <Group title="The job">{(['category', 'level'] as const).map(facet)}</Group>
      <Group title="Location">{(['region', 'city'] as const).map(facet)}</Group>
      <Group title="Job type and work model">{(['job_type', 'work_model'] as const).map(facet)}</Group>
      <Group title="Skills and technologies">
        {facet('skills')}
        {f.skills.length > 1 && (
          <ChoiceSelect label="Jobs must have" value={f.skills_mode} options={{ any: 'Any of these skills', all: 'All of these skills' }}
            onChange={(m) => set({ skills_mode: m as Facets['skills_mode'] })} />
        )}
      </Group>
      <Group title="Years of experience the job asks for">
        <div className="flex items-center gap-2 text-[13px]">
          <Input type="number" min={0} max={50} placeholder="from" aria-label="At least this many years" className="bg-card h-8"
            value={f.years_min ?? ''} onChange={(e) => set({ years_min: years(e.target.value) })} />
          <span className="text-muted-foreground">to</span>
          <Input type="number" min={0} max={50} placeholder="any" aria-label="At most this many years" className="bg-card h-8"
            value={f.years_max ?? ''} onChange={(e) => set({ years_max: years(e.target.value) })} />
        </div>
        {answer && <p className="text-muted-foreground text-xs">{answer.years.stated} jobs state the years they ask for; {answer.years.unknown} don't. 0 to 0 shows jobs that ask for none.</p>}
      </Group>
      <Group title="Source and language">{(['source', 'language'] as const).map(facet)}</Group>
      <label className="flex items-start gap-2 text-[13px]">
        <Switch checked={f.keep_unknown} onCheckedChange={(keep_unknown) => set({ keep_unknown })} className="mt-0.5" />
        <span>Keep jobs that don't say<span className="text-muted-foreground block text-xs">When a filter is set and a posting doesn't state that field (level, location, job type, work model, years), keep it in the list.</span></span>
      </label>
    </div>
  )
}
