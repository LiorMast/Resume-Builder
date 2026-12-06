// The job feed's facets as the page handles them: defaults, the chips that show what narrows the list, and the
// choices each facet offers. The backend (backend/feed/filters.py) cleans and applies them.
import type { Facets, ListFacet } from '@/api/types'
import { FACET_LABELS, FACET_ORDER, WINDOW_LABELS } from './labels'

export const LIST_FACETS: ListFacet[] = ['category', 'level', 'country', 'region', 'city', 'job_type', 'work_model', 'skills', 'source', 'language']
/** Facets a posting may leave out; "Keep jobs that don't say" decides whether those postings stay. */
export const STATED_BY_POSTING: ListFacet[] = ['level', 'country', 'region', 'city', 'job_type', 'work_model']

export const DEFAULT_FACETS: Facets = {
  window: 'two_weeks', query: '', category: [], level: [], country: ['Israel'], region: [], city: [], job_type: [], work_model: [],
  skills: [], source: [], language: [], skills_mode: 'any', years_min: null, years_max: null, keep_unknown: true,
}

/** Every filter back to its default, except whether postings that leave a field out are kept. */
export const clearedFacets = (f: Facets): Facets => ({ ...DEFAULT_FACETS, keep_unknown: f.keep_unknown })

export interface Chip { name: keyof Facets; value: string | number; label: string }

export function chipLabel(name: keyof Facets, value: string | number): string {
  if (name === 'window') return `Posted: ${WINDOW_LABELS[value] ?? value}`
  if (name === 'query') return `Text: “${value}”`
  if (name === 'years_min') return `At least ${value} years`
  if (name === 'years_max') return value === 0 ? 'No experience asked' : `Up to ${value} years`
  return FACET_LABELS[name]?.[value] ?? String(value)
}

const isDefault = (f: Facets, name: ListFacet) => f[name].join('\n') === DEFAULT_FACETS[name].join('\n')

/** One chip per value of a facet that differs from its default (the default country shows no chip). */
export function activeChips(f: Facets): Chip[] {
  const chips: Chip[] = []
  if (f.window !== DEFAULT_FACETS.window) chips.push({ name: 'window', value: f.window, label: chipLabel('window', f.window) })
  if (f.query.trim()) chips.push({ name: 'query', value: f.query, label: chipLabel('query', f.query.trim()) })
  for (const name of LIST_FACETS) if (!isDefault(f, name)) for (const v of f[name]) chips.push({ name, value: v, label: chipLabel(name, v) })
  for (const name of ['years_min', 'years_max'] as const) {
    const v = f[name]
    if (v !== null) chips.push({ name, value: v, label: chipLabel(name, v) })
  }
  return chips
}

/** The facets without the chip's value. */
export function dropChip(f: Facets, chip: Chip): Facets {
  const name = chip.name
  if (LIST_FACETS.includes(name as ListFacet)) return { ...f, [name]: f[name as ListFacet].filter((v) => v !== chip.value) }
  return { ...f, [name]: DEFAULT_FACETS[name] }
}

/** A facet's choices: those that would show jobs, plus those already picked, in the fixed order or by count. */
export function facetOptions(name: ListFacet, counts: Record<string, number>, selected: string[]): string[] {
  const present = Object.keys(counts).filter((v) => v && counts[v])
  const order = FACET_ORDER[name]
  if (order) return order.filter((v) => present.includes(v) || selected.includes(v))
  return [...new Set([...present, ...selected])].sort((a, b) => (counts[b] ?? 0) - (counts[a] ?? 0) || a.localeCompare(b))
}

/** Text with one entry per line ↔ the list of entries (trimmed, blank lines dropped). */
export const toLines = (list: string[]) => list.join('\n')
export const fromLines = (text: string) => text.split('\n').map((s) => s.trim()).filter(Boolean)

/** "today", "yesterday", "3 days ago". */
export function ago(iso: string, now = new Date()): string {
  if (!iso) return ''
  const days = Math.floor((now.getTime() - new Date(iso).getTime()) / 86_400_000)
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`
}
