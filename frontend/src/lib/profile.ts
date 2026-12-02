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

const TITLES: Record<string, string> = { basics: 'Basics', skillInventory: 'Skill inventory', softSkills: 'Soft skills', targetTracks: 'Target tracks', meta: 'Meta' }
export const sectionTitle = (k: string) => TITLES[k] ?? k.replace(/(?<!^)(?=[A-Z])/g, ' ').replace(/^./, (c) => c.toUpperCase())

/** Which top-level sections a validation problem is about (by section name or an entry id in it). */
export function problemSections(problems: string[], profile: Obj): Set<string> {
  const out = new Set<string>()
  for (const key of Object.keys(profile)) {
    const ids = Array.isArray(profile[key]) ? (profile[key] as Json[]).filter(isObj).map((e) => e.id).filter((x): x is string => typeof x === 'string' && !!x) : []
    if (problems.some((p) => p.includes(`'${key}`) || p.includes(`${key}[`) || p.includes(`${key}.`) || p.includes(` ${key} `)
      || (key === 'skillInventory' && p.startsWith('Skill '))
      || ids.some((id) => p.includes(`'${id}'`) || p.includes(`'${id}.`) || p.includes(`in ${id}`)))) out.add(key)
  }
  return out
}

export const FACT_STATUSES = ['verified', 'unconfirmed']
export const COLUMN_CHOICES: Record<string, string[]> = { status: FACT_STATUSES, tier: ['evidenced', 'listed', 'rare', 'rejected'] }
