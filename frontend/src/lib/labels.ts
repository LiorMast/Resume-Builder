// Words the interface shows for values the data uses.
import type { Status } from '@/api/types'

export const SECTION_LABELS: Record<string, string> = {
  title: 'Titles', summary: 'Summaries', summary_expertise: 'Expertise',
  summary_responsibilities: 'Responsibilities', summary_achievements: 'Achievements',
  key_achievement: 'Key achievements', exp_header: 'Job headers', exp_group: 'Job groups', exp_bullet: 'Job bullets',
  project_header: 'Project headers', project_desc: 'Projects', military_header: 'Military headers',
  military_desc: 'Military', edu_line: 'Education', coursework: 'Coursework', cert: 'Certificates',
  skills_line: 'Skills', languages: 'Languages', cover_letter: 'Cover letters',
}
export const sectionLabel = (s: string) => SECTION_LABELS[s] ?? s

export const STATUSES: Status[] = ['verified', 'unconfirmed', 'unreviewed', 'embellished', 'unsupported', 'incorrect']

/** Which colour family a status belongs to. */
export function statusTone(s: string): 'ok' | 'warn' | 'bad' | 'edit' {
  if (s === 'verified') return 'ok'
  if (s === 'unconfirmed' || s === 'unreviewed') return 'warn'
  if (s === 'edited' || s === 'llm') return 'edit'
  return 'bad'
}

export const statusLabel = (s: string) => (s === 'llm' ? 'AI-written' : s)

export const PROVIDERS = ['gemini', 'groq', 'nvidia', 'claude'] as const
export const PROVIDER_LABELS: Record<string, string> = {
  gemini: 'Gemini', groq: 'Groq', nvidia: 'NVIDIA', claude: 'Claude (Claude Code)',
}

/** The numeric resume options, as the Options popover and the Settings defaults both show them. */
export const OPTION_NUMBERS = [
  { key: 'max_bullets', label: 'Bullets per job', min: 1, max: 10, step: 1 },
  { key: 'max_projects', label: 'Projects', min: 1, max: 20, step: 1 },
  { key: 'per_cat', label: 'Skills per category', min: 2, max: 30, step: 1 },
  { key: 'max_cats', label: 'Skill categories', min: 1, max: 15, step: 1 },
  { key: 'page_goal', label: 'Length goal (pages)', min: 0.5, max: 5, step: 0.1 },
  { key: 'shorten_over', label: 'Use short versions past (pages)', min: 0.5, max: 5, step: 0.1 },
] as const
export type OptionNumber = (typeof OPTION_NUMBERS)[number]

// ---------------------------------------------------------------- job feed (values from backend/feed)
export const WINDOW_LABELS: Record<string, string> = {
  today: 'Past 24 hours', three_days: 'Past 3 days', week: 'Past week', two_weeks: 'Past 2 weeks', month: 'Past month', all: 'Any time',
}
export const SHOW_LABELS: Record<string, string> = { new: 'New, matching my profile', feed: 'Matching my profile', saved: 'Saved', removed: 'Removed', all: 'Every job' }
export const SORT_LABELS: Record<string, string> = { match: 'Best match', newest: 'Newest', fewest_years: 'Fewest years asked' }
export const SOURCE_LABELS: Record<string, string> = {
  greenhouse: 'Greenhouse', lever: 'Lever', ashby: 'Ashby', comeet: 'Comeet', smartrecruiters: 'SmartRecruiters', jobvite: 'Jobvite',
  successfactors: 'SuccessFactors', radancy: 'Radancy', workday: 'Workday', careers_page: 'Careers site', linkedin: 'LinkedIn', manual: 'Added by hand',
}
/** What a board name looks like, by hiring system (the plain ones are a single name). */
export const BOARD_PLACEHOLDERS: Record<string, string> = {
  comeet: 'COMPANY_UID:TOKEN',
  smartrecruiters: 'COMPANY_ID or COMPANY_ID:GB',
  jobvite: 'company or company:Country',
  successfactors: 'careers.example.com or careers.example.com:GB',
  radancy: 'jobs.example.com/en/location/…',
  workday: 'company.wd5.myworkdayjobs.com/Site',
  careers_page: 'www.example.com/careers',
  linkedin: 'COMPANY_ID or COMPANY_ID:Location',
}
export const LANGUAGE_LABELS: Record<string, string> = { en: 'English', he: 'Hebrew' }
export const LEVEL_LABELS: Record<string, string> = {
  student: 'Student / intern', junior: 'Junior / entry', mid: 'Mid-level', senior: 'Senior', lead: 'Lead / principal', executive: 'Head / VP',
}
export const WORK_LABELS: Record<string, string> = { remote: 'Remote', hybrid: 'Hybrid', onsite: 'On-site' }
export const JOB_TYPE_LABELS: Record<string, string> = {
  full_time: 'Full-time', part_time: 'Part-time', contract: 'Contract / freelance', temporary: 'Temporary', internship: 'Internship',
}
export const TIER_LABELS: Record<string, string> = { high: 'High match', good: 'Good match', low: 'Low match', unknown: 'Too few keywords to score' }

/** The fixed order of a facet's choices (the backend's tuples); facets not listed are ordered by count. */
export const FACET_ORDER: Partial<Record<string, string[]>> = {
  category: ['Software Development', 'Testing & QA', 'DevOps & Infrastructure', 'Data & AI', 'Security', 'Hardware & Embedded',
    'IT & Support', 'Design', 'Product', 'Customer Success', 'Sales & Marketing', 'Finance', 'HR & Recruiting',
    'Operations & Logistics', 'Legal', 'Other'],
  level: Object.keys(LEVEL_LABELS),
  region: ['Gush Dan', 'Center', 'Sharon', 'Shfela', 'Jerusalem', 'Haifa', 'North', 'South'],
  job_type: Object.keys(JOB_TYPE_LABELS),
  work_model: Object.keys(WORK_LABELS),
  language: Object.keys(LANGUAGE_LABELS),
}
export const FACET_TITLES: Record<string, string> = {
  category: 'Category', level: 'Level', country: 'Country', region: 'Region', city: 'City', job_type: 'Job type', work_model: 'Work model',
  skills: 'Skills', source: 'Source', language: 'Language',
}
/** Labels for a facet's values; values without one show as they are. */
export const FACET_LABELS: Record<string, Record<string, string>> = {
  level: LEVEL_LABELS, job_type: JOB_TYPE_LABELS, work_model: WORK_LABELS, source: SOURCE_LABELS, language: LANGUAGE_LABELS,
}
