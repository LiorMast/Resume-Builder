// Words and groups for applications (values from backend/apply/model.py).
import type { Tone } from '@/components/Pill'
import type { Answer, ApplicationStatus, ApplyMode, BankField, Provenance, Question, QuestionKind, SaveChoice } from '@/api/types'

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

/** The two ways to send, in the words the whole app uses. */
export const MODE_LABEL: Record<ApplyMode, string> = {
  auto: 'Automatic: send unless something is new',
  review: 'Review: stop before every send',
}

/** What a bank field holds, in plain words. */
export const KIND_LABEL: Record<QuestionKind, string> = {
  text: 'Text', long_text: 'Long text', number: 'Number', date: 'Date', choice: 'Choice', multi_choice: 'Choices',
  yes_no: 'Yes / No', checkbox: 'Checkbox', file: 'File',
}

/** The bank's fields the form always needs; they can't be deleted. */
const SPECIAL_FIELDS = ['resume', 'cover_letter']

/** A field key from a label, as the server makes one: letters (any script) and digits joined by "_", then "_2", "_3"…
 * when taken. */
export function fieldKey(label: string, taken: string[]): string {
  const base = (label.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []).join('_') || 'field'
  let key = base
  for (let n = 2; taken.includes(key); n++) key = `${base}_${n}`
  return key
}

/** The bank with a new, empty field of its own at the end. */
export function addField(fields: BankField[], label: string, kind: QuestionKind): BankField[] {
  const clean = label.trim()
  return [...fields, {
    key: fieldKey(clean, fields.map((f) => f.key)), label: clean, aliases: [], kind, value: '', source: 'own',
    sensitive: false, confirmed: false, questions: [], resolved: '', missing: true,
  }]
}

/** Fields with a value of their own can go; profile-linked ones and the resume and cover letter stay. */
export const canDelete = (f: BankField) => f.source === 'own' && !SPECIAL_FIELDS.includes(f.key)

