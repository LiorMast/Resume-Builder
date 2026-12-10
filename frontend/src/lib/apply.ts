// Words and groups for applications (values from backend/apply/model.py).
import type { Tone } from '@/components/Pill'
import type { Answer, ApplicationStatus, Provenance, Question, SaveChoice } from '@/api/types'

/** Statuses of an application still under way: a job has at most one. */
export const ACTIVE_STATUSES: ApplicationStatus[] = ['queued', 'preparing', 'review', 'approved', 'submitting', 'needs_you']
export const isActive = (s: ApplicationStatus) => ACTIVE_STATUSES.includes(s)
/** Sent, or maybe sent: a job with one takes no new (real) send. */
export const isSent = (s: ApplicationStatus) => s === 'submitted' || s === 'unsure'

export const STATUS_LABEL: Record<ApplicationStatus, string> = {
  queued: 'Queued', preparing: 'Filling…', review: 'Needs you', approved: 'Approved', submitting: 'Sending…',
  submitted: 'Sent', unsure: 'Check if sent', needs_you: 'Needs you', filled: 'Dry run done', failed: 'Failed',
  cancelled: 'Cancelled',
}

/** Its colour: done green, waiting for you amber, failed red, the rest grey. */
export function statusTone(s: ApplicationStatus): 'ok' | 'warn' | 'bad' | 'muted' {
  if (s === 'submitted' || s === 'filled') return 'ok'
  if (bucket(s) === 'needs') return 'warn'
  return s === 'failed' ? 'bad' : 'muted'
}

/** The group the Applications page lists it under. */
export function bucket(s: ApplicationStatus): 'needs' | 'progress' | 'sent' | 'other' {
  if (s === 'review' || s === 'needs_you' || s === 'unsure') return 'needs'
  if (s === 'submitted') return 'sent'
  return isActive(s) ? 'progress' : 'other'
}

export const PROVENANCE_LABEL: Record<Provenance, string> = {
  bank: 'Bank', profile: 'Profile', file: 'File', guessed: 'Guessed', ai_mapped: 'AI matched', ai_option: 'AI picked',
  ai_drafted: 'AI draft', missing: 'Missing', blank: 'Left blank',
}

/** An answer you haven't approved before (new or missing); optional questions left blank don't count. */
export const isNew = (a: Answer) => !a.known && a.source !== 'blank'

/** The provenance pill's colour: green when filled without asking, amber while it needs checking. */
export function provenanceTone(a: Answer): Tone {
  if (a.source === 'missing') return 'bad'
  if (a.source === 'blank') return 'muted'
  return a.known ? 'ok' : 'warn'
}

/** Your changes to answers in the review, by question id. */
export type AnswerEdits = Record<string, { value: string | string[]; save?: 'bank' | 'job' }>

const valueOf = (a: Answer, edits: AnswerEdits) => edits[a.qid]?.value ?? a.value
const isEmpty = (v: string | string[]) => (Array.isArray(v) ? v.length === 0 : !v.trim())

/** Where a new or edited answer is kept unless you choose: the bank, except long texts (written for this job). */
export function defaultSave(question: Question | undefined): 'bank' | 'job' {
  return question?.kind === 'long_text' ? 'job' : 'bank'
}

/** What Approve sends: every answer with your edits, and for each new or edited one where to keep it. */
export function approvalPayload(questions: Question[], answers: Answer[], edits: AnswerEdits) {
  const byId = new Map(questions.map((q) => [q.id, q]))
  return {
    answers: answers.map((a) => {
      const edit = edits[a.qid]
      const changed = isNew(a) || (edit !== undefined && JSON.stringify(edit.value) !== JSON.stringify(a.value))
      const save: SaveChoice = edit?.save ?? (changed ? defaultSave(byId.get(a.qid)) : a.save)
      return { qid: a.qid, value: valueOf(a, edits), save }
    }),
  }
}

/** Every required question has an answer. */
export function canApprove(questions: Question[], answers: Answer[], edits: AnswerEdits): boolean {
  const required = new Set(questions.filter((q) => q.required).map((q) => q.id))
  return answers.every((a) => !required.has(a.qid) || !isEmpty(valueOf(a, edits)))
}

const SITE_LABEL: Record<string, string> = {
  greenhouse: 'Greenhouse', comeet: 'Comeet', ashby: 'Ashby', lever: 'Lever', generic: 'Any other page',
}
/** The site an application runs on, named by its recipe (a recorded macro by its name). */
export const siteLabel = (recipe: string) => SITE_LABEL[recipe] ?? (recipe.replace(/^recorded:/, '') || '—')
