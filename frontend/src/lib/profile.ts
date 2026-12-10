// Shape rules for the profile editor (ported from tools/profile_edit.py and the Streamlit editor).
export type Json = string | number | boolean | null | Json[] | { [k: string]: Json }
export type Obj = { [k: string]: Json }

export const isObj = (v: Json): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v)
const scalar = (v: Json) => v === null || ['string', 'number', 'boolean'].includes(typeof v)
const strList = (v: Json) => Array.isArray(v) && v.every((x) => typeof x === 'string' && !x.includes(';'))
export const isLong = (v: Json) => typeof v === 'string' && (v.length > 90 || v.includes('\n'))

/** A list of flat records (scalars or lists of short strings) that can be edited as one table. */
export const isTable = (v: Json[]) => v.length > 0 && v.every((r) => isObj(r) && Object.values(r).every((x) => scalar(x) || strList(x)))

/** An empty value with the same shape: the template for a new entry. */
export function blankLike(v: Json): Json {
  if (Array.isArray(v)) return []
  if (isObj(v)) return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, blankLike(x)]))
  if (typeof v === 'boolean') return false
  if (typeof v === 'number') return 0
  return typeof v === 'string' ? '' : null
}

export function entryTitle(e: Obj, fallback: string): string {
  for (const k of ['name', 'position', 'institution', 'unit', 'language', 'id']) {
    if (typeof e[k] === 'string' && (e[k] as string).trim()) return e[k] as string
  }
  return fallback
}

const TITLES: Record<string, string> = { basics: 'About you', skillInventory: 'Skills', softSkills: 'Soft skills', targetTracks: 'Target tracks', meta: 'Notes & decisions' }
export const sectionTitle = (k: string) => TITLES[k] ?? k.replace(/(?<!^)(?=[A-Z])/g, ' ').replace(/^./, (c) => c.toUpperCase())

/** Whether a validation problem is about the entry with this id (or one of its facts). */
export const mentionsEntry = (problem: string, id: string) => problem.includes(`'${id}'`) || problem.includes(`'${id}.`) || problem.includes(`in ${id}`)

/** Which top-level sections a validation problem is about (by section name or an entry id in it). */
export function problemSections(problems: string[], profile: Obj): Set<string> {
  const out = new Set<string>()
  for (const key of Object.keys(profile)) {
    const ids = Array.isArray(profile[key]) ? (profile[key] as Json[]).filter(isObj).map((e) => e.id).filter((x): x is string => typeof x === 'string' && !!x) : []
    if (problems.some((p) => p.includes(`'${key}`) || p.includes(`${key}[`) || p.includes(`${key}.`) || p.includes(` ${key} `)
      || (key === 'skillInventory' && p.startsWith('Skill '))
      || ids.some((id) => mentionsEntry(p, id)))) out.add(key)
  }
  return out
}

export const FACT_STATUSES = ['verified', 'unconfirmed']
export const SKILL_TIERS = ['evidenced', 'listed', 'rare', 'rejected']
export const COLUMN_CHOICES: Record<string, string[]> = { status: FACT_STATUSES, tier: SKILL_TIERS }

/** What each skill tier means, for the legend. */
export const TIER_MEANING: Record<string, string> = {
  evidenced: 'backed by your work or studies; can go on resumes',
  listed: 'not backed up; sentences naming it are unconfirmed',
  rare: 'seldom used; sentences naming it are unconfirmed',
  rejected: 'never used; sentences naming it are unsupported',
}

/** The `skills` section rebuilt from the inventory: each category with its evidenced skills. Categories and the skills
 *  in them keep their order (and other keys) from `previous`; new ones go last, A→Z. Categories with none are dropped. */
export function syncSkills(inventory: Obj[], previous: Json): Obj[] {
  const byCategory = new Map<string, string[]>()
  for (const s of inventory) {
    if (s.tier !== 'evidenced') continue
    const cat = String(s.category ?? '')
    byCategory.set(cat, [...(byCategory.get(cat) ?? []), String(s.name)])
  }
  const old = Array.isArray(previous) ? previous.filter(isObj) : []
  const order = [...new Set([...old.map((c) => String(c.name)), ...byCategory.keys()])]
  return order.filter((cat) => byCategory.has(cat)).map((cat) => {
    const before = old.find((c) => c.name === cat)
    const kept = (Array.isArray(before?.keywords) ? before.keywords : []).map(String)
    const names = byCategory.get(cat)!
    const added = names.filter((n) => !kept.includes(n)).sort((a, b) => a.localeCompare(b, 'en', { sensitivity: 'base' }))
    return { ...before, name: cat, keywords: [...kept.filter((n) => names.includes(n)), ...added] }
  })
}
