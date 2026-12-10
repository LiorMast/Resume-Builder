// Words and groups for applications (values from backend/apply/model.py).
import type { Answer, ApplicationStatus, Provenance } from '@/api/types'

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
