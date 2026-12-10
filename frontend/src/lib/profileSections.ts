// What each profile section holds, in plain words, and the rules for adding to it.
import { blankLike, isObj, type Json, type Obj, syncSkills } from './profile'

export type FieldKind = 'text' | 'long' | 'year' | 'list' | 'number' | 'bool' | 'table'

export interface FieldSpec {
  key: string
  label: string
  kind: FieldKind
  /** Printed as the entry's headline, so it can't be empty (tools/profile_edit.py REQUIRED_FIELDS). */
  required?: boolean
  /** Rarely needed: folded under "More details". */
  more?: boolean
  /** A table's columns, for when it has no rows yet. */
  columns?: string[]
  /** Also asked when adding an entry (besides the required fields and years). */
  quick?: boolean
}

export interface SectionSpec {
  title: string
  singular: string
  fields: FieldSpec[]
  /** The entry's title and where it was (company, unit, institution…). */
  headline: (e: Obj) => string
  place: (e: Obj) => string
  /** The field a new entry's id is made from (the company, unit, institution or name). */
  idFrom: string
  /** Where its year is, for placing a new entry; without one, new entries go first. */
  yearKey?: 'startDate' | 'date'
  /** Keys every new entry gets: the generator and the fact sheets read them (REQUIRED_KEYS in profile_edit.py). */
  template: Obj
}

const s = (v: Json | undefined) => (typeof v === 'string' ? v.trim() : '')
const YEARS: FieldSpec[] = [{ key: 'startDate', label: 'From', kind: 'year' }, { key: 'endDate', label: 'To', kind: 'year' }]

/** Sections whose entries have ids and facts, in the order the page lists them. */
export const ENTRY_SECTIONS = ['work', 'military', 'education', 'certificates', 'projects'] as const

export const SECTIONS: Record<string, SectionSpec> = {
  work: {
    title: 'Work', singular: 'job', yearKey: 'startDate',
    headline: (e) => s(e.position), place: (e) => s(e.name), idFrom: 'name',
    template: { name: '', position: '', startDate: '', endDate: '' },
    fields: [
      { key: 'position', label: 'Title', kind: 'text', required: true },
      { key: 'name', label: 'Company', kind: 'text', required: true },
      ...YEARS,
      { key: 'highlights', label: 'Highlights', kind: 'list', more: true },
      { key: 'aliases', label: 'Other names for the company', kind: 'list', more: true },
      { key: 'dateNote', label: 'Note about the dates', kind: 'long', more: true },
    ],
  },
  military: {
    title: 'Military', singular: 'service', yearKey: 'startDate',
    headline: (e) => s(e.position), place: (e) => s(e.unit), idFrom: 'unit',
    template: { unit: '', position: '', startDate: '', endDate: '' },
    fields: [
      { key: 'position', label: 'Role', kind: 'text', required: true },
      { key: 'unit', label: 'Unit', kind: 'text', required: true },
      ...YEARS,
      { key: 'volunteer', label: 'Volunteered', kind: 'bool' },
      { key: 'volunteerNote', label: 'About volunteering', kind: 'long' },
      { key: 'positionVariants', label: 'Other ways to write the role', kind: 'list', more: true },
    ],
  },
  education: {
    title: 'Education', singular: 'degree', yearKey: 'startDate',
    headline: (e) => [s(e.studyType), s(e.area)].filter(Boolean).join(' in '), place: (e) => s(e.institution), idFrom: 'institution',
    template: { institution: '', studyType: '', area: '', specialization: '', score: '', honors: [], coursesDetailed: [], startDate: '', endDate: '' },
    fields: [
      { key: 'studyType', label: 'Degree', kind: 'text', required: true },
      { key: 'area', label: 'Field of study', kind: 'text', required: true },
      { key: 'institution', label: 'Institution', kind: 'text', required: true },
      ...YEARS,
      { key: 'specialization', label: 'Specialization', kind: 'text' },
      { key: 'score', label: 'GPA', kind: 'text' },
      { key: 'credits', label: 'Credits', kind: 'number' },
      { key: 'finalProject', label: 'Final project', kind: 'text' },
      { key: 'honors', label: 'Honors', kind: 'list' },
      { key: 'coursesDetailed', label: 'Courses', kind: 'table', columns: ['name', 'grade', 'credits', 'year'] },
      { key: 'courses', label: 'Short course list', kind: 'list', more: true },
    ],
  },
  certificates: {
    title: 'Certificates', singular: 'certificate', yearKey: 'date',
    headline: (e) => s(e.name), place: (e) => s(e.issuer), idFrom: 'name',
    template: { name: '', issuer: '', date: '', type: '', note: '' },
    fields: [
      { key: 'name', label: 'Name', kind: 'text', required: true },
      { key: 'issuer', label: 'Issuer', kind: 'text', quick: true },
      { key: 'date', label: 'Year', kind: 'year' },
      { key: 'type', label: 'Type', kind: 'text', quick: true },
      { key: 'note', label: 'Note', kind: 'long' },
    ],
  },
  projects: {
    title: 'Projects', singular: 'project',
    headline: (e) => s(e.name), place: (e) => s(e.type), idFrom: 'name',
    template: { name: '', type: '' },
    fields: [
      { key: 'name', label: 'Name', kind: 'text', required: true },
      { key: 'type', label: 'Type', kind: 'text', quick: true },
      ...YEARS,
      { key: 'roles', label: 'Your roles', kind: 'list' },
      { key: 'description', label: 'Description', kind: 'long', quick: true },
      { key: 'teamSize', label: 'Team size', kind: 'number' },
      { key: 'partner', label: 'Partner', kind: 'text' },
      { key: 'supervisor', label: 'Supervisor', kind: 'text' },
      { key: 'grade', label: 'Grade', kind: 'number' },
      { key: 'url', label: 'Link', kind: 'text' },
      { key: 'teamRoles', label: 'Team roles', kind: 'long', more: true },
      { key: 'aliases', label: 'Other names', kind: 'list', more: true },
      { key: 'context', label: 'Context', kind: 'long', more: true },
      { key: 'resumeRule', label: 'Resume rule', kind: 'long', more: true },
    ],
  },
}

/** Labels for keys outside the entry sections (and their nested objects). */
const LABELS: Record<string, Record<string, string>> = {
  basics: { name: 'Name', label: 'Headline', email: 'Email', phone: 'Phone', summary: 'Summary', location: 'Location', profiles: 'Profiles',
    city: 'City', countryCode: 'Country code', network: 'Network', username: 'Username', url: 'Link' },
  languages: { language: 'Language', fluency: 'Fluency', he: 'Hebrew name' },
}
const COMMON: Record<string, string> = {
  startDate: 'From', endDate: 'To', date: 'Year', he: 'Hebrew', name_he: 'Hebrew name', facts: 'Facts', aliases: 'Other names',
}

/** A key in plain words: the section's own label, a common one, or the key itself ("resumeRule" → "Resume rule"). */
export function fieldLabel(section: string | undefined, key: string): string {
  const own = section ? (SECTIONS[section]?.fields.find((f) => f.key === key)?.label ?? LABELS[section]?.[key]) : undefined
  if (own) return own
  if (COMMON[key]) return COMMON[key]
  const words = key.replace(/_/g, ' ').replace(/(?<=[a-z0-9])(?=[A-Z])/g, ' ').toLowerCase()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function yearsText(e: Obj): string {
  if (s(e.date)) return s(e.date)
  const [from, to] = [s(e.startDate), s(e.endDate)]
  return from && to ? `${from} – ${to}` : from || to
}

/** How an entry reads in the list: "QA Engineer", "Acme · 2024 – Present". */
export function entryHeadline(section: string, e: Obj): { title: string; subtitle: string } {
  const spec = SECTIONS[section]
  return {
    title: spec.headline(e) || `Untitled ${spec.singular}`,
    subtitle: [spec.place(e), yearsText(e)].filter(Boolean).join(' · '),
  }
}

/** A list of facts ({id, text, status}), not a list of plain lines such as military's Hebrew `he.facts`. */
export const isFactList = (v: Json | undefined): v is Obj[] => Array.isArray(v) && v.length > 0 && v.every((f) => isObj(f) && 'text' in f && 'status' in f)

export const factsOf = (e: Obj): Obj[] => (Array.isArray(e.facts) ? e.facts.filter(isObj) : [])
export const unconfirmedCount = (e: Obj) => factsOf(e).filter((f) => f.status === 'unconfirmed').length
const entries = (p: Obj, section: string): Obj[] => (Array.isArray(p[section]) ? (p[section] as Json[]).filter(isObj) : [])

/** The section an entry id is in. */
export const sectionOf = (p: Obj, id: string) => ENTRY_SECTIONS.find((sec) => entries(p, sec).some((e) => e.id === id))

/** A new entry's id: its name as a slug ("Acme Ltd." → acme_ltd), or "work_3" when the name has no Latin letters; never taken. */
export function newEntryId(p: Obj, section: string, name: string): string {
  const taken = new Set(ENTRY_SECTIONS.flatMap((sec) => entries(p, sec).map((e) => e.id)))
  const slug = name.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 30)
  const base = slug || section
  let n = slug ? 1 : entries(p, section).length + 1
  let id = slug && n === 1 ? slug : `${base}_${n}`
  while (taken.has(id)) id = `${base}_${++n}`
  return id
}

export interface NewFact { text: string; status: string }

/** The facts with new ones added under `entityId` (blank ones skipped). */
export function withFacts(entityId: string, facts: Obj[], added: NewFact[]): Obj[] {
  const out = [...facts]
  for (const f of added) {
    const text = f.text.trim()
    if (!text) continue
    const ids = new Set(out.map((x) => x.id))
    let n = out.length + 1
    while (ids.has(`${entityId}.fact${n}`)) n++
    out.push({ id: `${entityId}.fact${n}`, text, status: f.status })
  }
  return out
}

const yearOf = (v: Json | undefined) => Number.parseInt(String(v ?? '').slice(0, 4), 10)

/** Where a new entry goes: by its year, newest first (the resume lists them in this order); without one, first. */
function insertAt(section: string, list: Obj[], entry: Obj): Obj[] {
  const key = SECTIONS[section].yearKey
  const year = key ? yearOf(entry[key]) : Number.NaN
  let i = Number.isNaN(year) ? 0 : list.findIndex((e) => yearOf(e[key!]) <= year)
  if (i < 0) i = list.length
  return [...list.slice(0, i), entry, ...list.slice(i)]
}

/** The profile with a new entry: the section's template and today's shape, then `values`, then its facts. */
export function addEntry(p: Obj, section: string, values: Obj, facts: NewFact[]): { profile: Obj; id: string } {
  const spec = SECTIONS[section]
  const list = entries(p, section)
  const id = newEntryId(p, section, s(values[spec.idFrom]))
  const entry: Obj = { ...spec.template, ...(list[0] ? blankLike(list[0]) as Obj : {}), ...values, id }
  entry.facts = withFacts(id, [], facts)
  return { profile: { ...p, [section]: insertAt(section, list, entry) }, id }
}

/** The profile with facts added to one entry. */
export function addFacts(p: Obj, entityId: string, texts: string[], status: string): Obj {
  const section = sectionOf(p, entityId)
  if (!section) return p
  return { ...p, [section]: entries(p, section).map((e) => (e.id === entityId ? { ...e, facts: withFacts(entityId, factsOf(e), texts.map((text) => ({ text, status }))) } : e)) }
}

export interface Draft {
  facts: { entity: string; text: string; status: string }[]
  entries: { section: string; fields: Obj; facts: NewFact[] }[]
  skills: { name: string; category: string; tier: string }[]
}

/** The profile with the suggestions you picked, and the list item to show first (`work:acme`, `skills`). */
export function applyDraft(p: Obj, draft: Draft): { profile: Obj; firstId: string } {
  let profile = p
  let firstId = ''
  for (const e of draft.entries) {
    const r = addEntry(profile, e.section, e.fields, e.facts)
    profile = r.profile
    firstId ||= `${e.section}:${r.id}`
  }
  for (const f of draft.facts) {
    profile = addFacts(profile, f.entity, [f.text], f.status)
    firstId ||= `${sectionOf(profile, f.entity)}:${f.entity}`
  }
  if (draft.skills.length) {
    const added = draft.skills.map(({ name, category, tier }) => ({ name, category, tier, evidence: [], resumeCount: 0 }))
    const inventory = [...entries(profile, 'skillInventory'), ...added]
    profile = { ...profile, skillInventory: inventory, skills: syncSkills(inventory, profile.skills) }
    firstId ||= 'skills'
  }
  return { profile, firstId }
}
