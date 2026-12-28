import type { Facets, FeedSearch, ListFacet } from '@/api/types'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { FacetSelect } from '@/components/FilterBar'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { YearsRange } from '@/components/YearsRange'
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

/** The facet panel: each choice shows how many jobs it would show given the other filters. On a phone it is in a drawer, which
 *  has the title and Clear all. */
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

  const facets = (...names: ListFacet[]) => <div className="space-y-1.5 max-md:grid max-md:grid-cols-2 max-md:gap-2">{names.map(facet)}</div>

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between max-md:hidden">
        <h2 className="font-semibold">Filters</h2>
        {activeChips(f).length > 0 && (
          <Button size="xs" variant="ghost" onClick={() => view.setFacets(clearedFacets(f), true)}>Clear all</Button>
        )}
      </div>
      <SearchAssistant view={view} />
      <PresetsMenu view={view} />
      <ChoiceSelect label="Posted" showLabel value={f.window} options={WINDOW_LABELS} onChange={(window) => set({ window })} />
      <Group title="The job">{facets('category', 'level')}</Group>
      <Group title="Location">{facets('country', 'region', 'city')}</Group>
      <Group title="Job type and work model">{facets('job_type', 'work_model')}</Group>
      <Group title="Skills and technologies">
        {facet('skills')}
        {f.skills.length > 1 && (
          <ChoiceSelect label="Jobs must have" value={f.skills_mode} options={{ any: 'Any of these skills', all: 'All of these skills' }}
            onChange={(m) => set({ skills_mode: m as Facets['skills_mode'] })} />
        )}
      </Group>
      <Group title="Years of experience the job asks for">
        <YearsRange from={f.years_min} to={f.years_max} onChange={(lo, hi) => set({ years_min: lo, years_max: hi })} />
        {answer && <p className="text-muted-foreground text-xs">{answer.years.stated} jobs state the years they ask for; {answer.years.unknown} don't. 0 to 0 shows jobs that ask for none.</p>}
      </Group>
      <Group title="Source and language">{facets('source', 'language')}</Group>
      <label className="flex items-start gap-2 text-[13px]">
        <Switch checked={f.keep_unknown} onCheckedChange={(keep_unknown) => set({ keep_unknown })} className="mt-0.5" />
        <span>Keep jobs that don't say<span className="text-muted-foreground block text-xs">When a filter is set and a posting doesn't state that field (level, country or other location, job type, work model, years), keep it in the list.</span></span>
      </label>
    </div>
  )
}
