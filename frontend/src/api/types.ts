// Shapes the Flask API returns (see backend/api/*). Resume shapes come from tools/generate.py.

export type Status =
  | 'verified' | 'unconfirmed' | 'unreviewed' | 'embellished' | 'unsupported' | 'incorrect' | 'edited' | 'llm'

export interface Bullet {
  slot: string
  source: string
  label: string
  text: string
  status: Status
  matched: string[]
  added?: boolean
}

export interface Entry {
  title: string
  dates: string
  lines: string[]
  bullets: Bullet[]
  entity?: string
}

export interface Resume {
  name: string
  contact: string[]
  title: string
  summary: Bullet & { entity: string }
  sections: { heading: string; entries: Entry[] }[]
  wanted: string[]
  matched: string[]
  gaps: string[]
}

export interface Link {
  id: number
  url: string
  normalized_url: string
  host: string
}

export interface Contact {
  name: string
  role: string
  email: string
  phone: string
}

export interface Options {
  allow: ('unconfirmed' | 'unreviewed')[]
  max_bullets: number
  max_projects: number
  per_cat: number
}

export interface Edit {
  label: string
  text: string
  source: string
  status: Status
  orig: string
}

export interface JobSummary {
  id: number
  title: string
  company: string
  location: string
  sent_version_id: number | null
  sent_at: string | null
  coverage: { matched: number; wanted: number } | null
  created_at: string
  updated_at: string
  n_versions: number
  links: Link[]
}

export interface Job extends Omit<JobSummary, 'n_versions'> {
  posting: string
  notes: string
  contacts: Contact[]
  options: Options | null
  edits: Record<string, Edit>
  added: unknown[]
  removed: string[]
  base_version_id: number | null
}

export interface IndexRow {
  keyword: string
  category: string
  aliases: string
  profile_tier: string
  n_verified: number
  n_parts: number
  n_resumes?: number
  sections?: string
  verified_part_ids?: string
}

export interface JobView {
  job: Job
  resume: Resume
  options: Options
  stale_edits: string[]
  keywords: IndexRow[]
}

export interface Candidate {
  source: string
  label: string
  text: string
  status: Status
  matched: string[]
  entity?: string
  section?: string
}

export interface SlotDetail {
  slot: { slot: string; kind: 'summary' | 'bullet'; entity: string; heading: string; entry: string }
  item: Bullet
  edited: boolean
  target: { kind: 'part' | 'fact'; id: string; text: string } | null
  same: Candidate[]
  other: Candidate[]
}

export interface Part {
  part_id: string
  section: string
  entity: string
  group_heading: string
  label: string
  text: string
  lang: string
  keywords: string[]
  status: Status
  status_note: string
  profile_facts: string[]
  claim_group: string
  uses: number
  tracks: string[]
  first_seen: string
  last_seen: string
  sources: string[]
}

export interface RankedPart extends Part {
  matched: string[]
  score: number
  in_resume: boolean
  entry: string
  action: 'add' | 'summary' | 'copy'
}

export interface VersionSummary {
  id: number
  job_id: number
  content_id: string
  title: string
  posting_keywords: string[]
  saved_at: string
  job_title: string
  company: string
  link: string | null
  sent: boolean
}

export interface Version extends VersionSummary {
  posting: string
  resume: Resume
  links?: Link[]
}

export interface Similar extends Version {
  matched: string[]
  missing: string[]
  similarity: number
}

export interface Duplicates {
  link: { id: number; title: string; company: string } | null
  similar: { id: number; title: string; company: string; created_at: string; similarity: number }[]
}

export interface PostingRead {
  title: string
  company: string
  location: string
  text: string
  sure: { title: boolean; company: boolean; location: boolean }
  complete?: boolean
  error?: string | null
  source?: string
  url?: string
  normalized_url?: string
  duplicates: Duplicates
}

export interface Meta {
  parts: number
  keywords: number
  jobs: number
  profile: boolean
  providers: Record<string, boolean>
  rebuild_needed: boolean
  ocr_langs: string[]
  built_at: string | null
}

export interface Settings {
  generate_defaults: Options
  llm_provider: string
}
