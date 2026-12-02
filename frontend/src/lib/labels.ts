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

export const PROVIDERS = ['gemini', 'groq', 'nvidia', 'bedrock'] as const
export const PROVIDER_LABELS: Record<string, string> = {
  gemini: 'Gemini', groq: 'Groq', nvidia: 'NVIDIA', bedrock: 'Claude on Bedrock',
}
