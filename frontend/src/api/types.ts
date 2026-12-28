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
  /** The theme it is shown and printed in (none on versions saved before there were themes: the default one). */
  theme?: string
}

/** A resume theme: a folder with a theme.json and a theme.css (see themes/README.md). */
export interface Theme {
  id: string
  name: string
  description: string
  /** Page margins of the PDF, in inches. */
  margins: { x: number; y: number }
  /** Headings of the sections moved up to right after the summary. */
  first: string[]
  /** Headings of the sections in the side column; "CONTACT" is the contact details. */
  side: string[]
  css: string
  /** It comes with the app. */
  built_in: boolean
  /** You made it, or changed one that comes with the app. */
  own: boolean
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
  /** Most skill categories shown; only those the posting asks for. Spoken languages are always added. */
  max_cats: number
  /** Target length in pages, in tenths (e.g. 1.5). Only reported, never enforced. */
  page_goal: number
  /** Past this many pages, linked short versions replace their sentences from the bottom up until it fits. */
  shorten_over: number
  /** A theme's id. */
  theme: string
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
  /** The application form's address ('' when unknown). */
  apply_url: string
  sent_version_id: number | null
  sent_at: string | null
  /** The job's newest application, if one was ever sent or tried. */
  application: { id: number; status: ApplicationStatus } | null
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
  /** Short versions linked to their sentence, by slot: what it read when shortened, and the short text. */
  shorts: Record<string, { before: string; text: string }>
  base_version_id: number | null
  /** The title picked for its resume, '' to take the posting's. */
  headline: string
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
  /** Whole entries and skill categories removed from this resume, to restore. */
  hidden: { key: string; label: string }[]
  keywords: IndexRow[]
  /** The short versions still linked to their sentence, in resume order (the fitter uses them from the last up). */
  shorts: { slot: string; label: string; text: string }[]
  /** The title the posting gives, '' when it is unclear. */
  posting_title: string
  /** Similar titles, from the title dictionary. */
  title_options: string[]
  /** The posting's title is unclear and none was picked: the AI may be asked. */
  guess_title: boolean
}

export interface ShortenItem {
  slot: string
  heading: string
  entry: string
  before: string
  after: string
  matched_before: string[]
  matched_after: string[]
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

/** A profile fact, and whether the job's resume has it: as a bullet, or said by a library sentence (`covered`). */
export interface ProfileFact {
  id: string
  text: string
  status: Status
  matched: string[]
  in_resume: boolean
  covered: boolean
}

/** A job, project or service of the profile, to add to a resume by hand. */
export interface ProfileEntry {
  entity: string
  kind: 'work' | 'projects' | 'military'
  title: string
  dates: string
  in_resume: boolean
  facts: ProfileFact[]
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

// ---------------------------------------------------------------- job feed
export type FeedTier = 'high' | 'good' | 'low' | 'unknown'
export type FeedStatus = '' | 'saved' | 'removed'
export type FeedShow = 'new' | 'feed' | 'saved' | 'removed' | 'all'
export type FeedSort = 'match' | 'newest' | 'fewest_years'

export interface FeedJob {
  id: string
  source: string
  company: string
  title: string
  url: string
  /** The hiring system's application form, when the board says where it is. */
  apply_url: string
  location: string
  description: string
  posted_at: string
  found_at: string
  last_seen: string
  language: string
  seniority: string
  work_model: string
  employment_type: string
  min_years: number | null
  category: string
  city: string
  region: string
  country: string
  also_at: { source: string; url: string; id: string }[]
  is_new: boolean
}

export interface FeedScore {
  percent: number | null
  tier: FeedTier
  matched: string[]
  missing: string[]
  role: string
  recommended: boolean
}

export interface FeedResult {
  job: FeedJob
  score: FeedScore
  status: FeedStatus
}

/** Facets with a list of choices (within one, choices are alternatives; across them, all must hold). */
export type ListFacet = 'category' | 'level' | 'country' | 'region' | 'city' | 'job_type' | 'work_model' | 'skills' | 'source' | 'language'

export type Facets = Record<ListFacet, string[]> & {
  window: string
  query: string
  skills_mode: 'any' | 'all'
  years_min: number | null
  years_max: number | null
  keep_unknown: boolean
}

export interface FeedSearch {
  results: FeedResult[]
  total: number
  base_total: number
  page: number
  n_pages: number
  hidden: number
  counts: Record<ListFacet, Record<string, number>>
  years: { stated: number; unknown: number }
  facets: Facets
  active: string[]
  pool_size: number
  n_companies: number
  fetched_at: string
  errors: Record<string, string>
  has_roles: boolean
  can_score: boolean
}

export interface FeedRefresh {
  fetched: number
  added: number
  updated: number
  pruned: number
  total: number
  errors: Record<string, string>
}

/** The background fetch: how many companies are done, and the last run's summary or error. */
export interface FeedFetchStatus {
  running: boolean
  done: number
  total: number
  /** The companies being read right now, in list order. */
  current: string[]
  result: FeedRefresh | null
  error: string
}

export interface ParsedQuery {
  facets: Facets
  applied: Partial<Facets>
  leftover: string[]
}

export interface FeedRole {
  name: string
  titles: string[]
  active: boolean
}

export interface FeedProfile {
  roles: FeedRole[]
  exclude_title: string[]
  exclude_text: string[]
  seniority: string[]
  work_model: string[]
  employment_type: string[]
  locations: string[]
  languages: string[]
  min_years: number | null
  max_years: number | null
}

export interface FeedCompany {
  company: string
  ats: string
  board: string
  enabled: boolean
  /** The company's careers page, kept for reference ('' when none). */
  url: string
}

export interface FeedCompanies {
  companies: FeedCompany[]
  systems: { ats: string; help: string }[]
}

/** The job board a pasted job link comes from, offered for the feed to follow. */
export interface BoardSuggestion {
  ats: string
  board: string
  company: string
  /** The board's public page, kept for reference ('' when not known). */
  url: string
  /** What "don't ask again" remembers. */
  key: string
  /** The fields to fill in or confirm. */
  check: ('company' | 'board')[]
}

// ---------------------------------------------------------------- auto-apply (backend/apply)
export type ApplicationStatus = 'queued' | 'preparing' | 'review' | 'approved' | 'submitting' | 'submitted' | 'unsure'
  | 'needs_you' | 'filled' | 'failed' | 'cancelled'
/** Automatic: send unless something is new. Review: stop before every send. */
export type ApplyMode = 'auto' | 'review'
export type QuestionKind = 'text' | 'long_text' | 'number' | 'date' | 'choice' | 'multi_choice' | 'yes_no' | 'checkbox' | 'file'
/** Where an answer came from. */
export type Provenance = 'bank' | 'profile' | 'file' | 'guessed' | 'ai_mapped' | 'ai_option' | 'ai_drafted' | 'missing' | 'blank'

/** A question as read from an application form. */
export interface Question {
  id: string
  label: string
  kind: QuestionKind
  required: boolean
  options: string[]
  name: string
  accept: string
  locator: string
}

/** Where an approved answer is kept: the field bank (filled on its own next time), this job only, or nowhere yet. */
export type SaveChoice = '' | 'bank' | 'job'

/** The answer to one question. `known`: approved before, so Automatic may send it. */
export interface Answer {
  qid: string
  value: string | string[]
  field: string
  source: Provenance
  known: boolean
  save: SaveChoice
}

export interface ApplyEvent {
  id: number
  at: string
  kind: string
  message: string
  has_shot: boolean
}

/** An application as the list shows it (without its questions and answers). */
export interface ApplicationSummary {
  id: number
  job_id: number
  job_title: string
  company: string
  version_id: number | null
  status: ApplicationStatus
  mode: ApplyMode
  dry_run: boolean
  attended: boolean
  recipe: string
  apply_url: string
  /** What you need to do, in words. */
  needs: string
  waiting_for: '' | 'code' | 'captcha' | 'login'
  error: string
  created_at: string
  updated_at: string
  submitted_at: string | null
  heartbeat_at: string | null
  /** The batch it was sent in; null when sent by hand. */
  batch: number | null
  /** Its turn in the queue: 0 by hand, 1 batch, 2 the batch's LinkedIn postings, 3 second try. */
  turn: number
}

/** One try to repair a failed application: the kind of fix, what it did, and the status it led to (or 'refused'). */
export interface FixTry {
  kind: 'steps' | 'code'
  what: string
  /** 'ready': not run yet, Retry uses it. */
  result: ApplicationStatus | 'refused' | 'ready'
  message: string
}

/** What a failed application's self-repair found and tried; the whole report is in `folder`. */
export interface Diagnosis {
  folder: string
  cause: string
  sent: '' | 'yes' | 'no' | 'unknown'
  permanent_fix: string
  /** The status it ended with; '' while it is still at it. */
  result: ApplicationStatus | ''
  note: string
  tries: FixTry[]
}

export interface Application extends ApplicationSummary {
  questions: Question[]
  answers: Answer[]
  events: ApplyEvent[]
  diagnosis: Diagnosis | null
  /** Claude is looking into a failure you reported. */
  diagnosing: boolean
}

export interface ApplicationList {
  applications: ApplicationSummary[]
  /** How many wait for you (review, needs you, check if sent). */
  needs_you: number
  /** The step the running application is in; null when there is none. */
  doing: Doing | null
}

/** A step under way, and for how long. */
export interface Doing {
  id: number
  step: string
  seconds: number
}

/** What starting a batch did (POST /batches). */
export interface BatchStarted {
  batch: number | null
  added: number
  left_out: { title: string; company: string; reason: string }[]
}

/** A field of the field bank, with the value it resolves to now. */
export interface BankField {
  key: string
  label: string
  aliases: string[]
  kind: QuestionKind
  value: string
  /** 'own', or 'profile:<path>' for a value read from the profile. */
  source: string
  sensitive: boolean
  confirmed: boolean
  questions: { text: string; options: string[]; value: string | string[] }[]
  resolved: string
  missing: boolean
}

export interface ApplySettings {
  mode: ApplyMode
  show_browser: boolean
  /** How often a failed application is tried again with a fix (0: only diagnosed)… */
  fix_tries: number
  /** …and how many of those, the last ones, with the recipe's code rewritten. */
  code_tries: number
}

/** A built-in recipe; `trusted` once a submission with it was approved (Automatic may then send without review). */
export interface RecipeInfo {
  key: string
  name: string
  trusted: boolean
}

/** One locator in a step's target chain, as Playwright's recorder wrote it. */
export interface TargetPart {
  by: 'role' | 'label' | 'text' | 'placeholder' | 'test_id' | 'alt_text' | 'title' | 'css'
  value: string
  name?: string
  exact?: boolean
  nth?: number
  has_text?: string
  has_text_re?: string
}

/** One replayed action; `value` may hold {{field_key}} placeholders. A popup step names the tab the next step opens. */
export interface MacroStep {
  action: 'goto' | 'click' | 'dblclick' | 'fill' | 'press' | 'check' | 'uncheck' | 'select' | 'upload' | 'wait' | 'popup'
  page: string
  frames: string[]
  target: TargetPart[]
  value: string
}

/** A macro you recorded: its steps up to `submit_step` fill the form, the rest send it. */
export interface RecordedRecipe extends RecipeInfo {
  pattern: string
  steps: MacroStep[]
  submit_step: number
  created_at: string
}

export interface Recipes {
  builtin: RecipeInfo[]
  recorded: RecordedRecipe[]
}

/** A recording in progress or finished: the steps, values left as typed, warnings and what couldn't be replayed. */
export interface Recording {
  status: 'recording' | 'done' | 'error'
  url: string
  steps?: MacroStep[]
  literals?: { step: number; value: string }[]
  warnings?: string[]
  unsupported?: string[]
  error?: string
}
