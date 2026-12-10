import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import type { Answer, ApplicationStatus } from '@/api/types'
import { ApplicationChip } from '@/features/apply/ApplicationChip'
import { ACTIVE_STATUSES, bucket, isNew, PROVENANCE_LABEL, STATUS_LABEL, statusTone } from './apply'

const ALL: ApplicationStatus[] = ['queued', 'preparing', 'review', 'approved', 'submitting', 'submitted', 'unsure',
  'needs_you', 'filled', 'failed', 'cancelled']

const answer = (a: Partial<Answer>): Answer => ({ qid: 'q', value: 'x', field: '', source: 'bank', known: true, save: true, ...a })

describe('application statuses', () => {
  it('puts every status in its group on the Applications page', () => {
    expect(Object.fromEntries(ALL.map((s) => [s, bucket(s)]))).toEqual({
      queued: 'progress', preparing: 'progress', review: 'needs', approved: 'progress', submitting: 'progress',
      submitted: 'sent', unsure: 'needs', needs_you: 'needs', filled: 'other', failed: 'other', cancelled: 'other',
    })
  })
  it('names every status in words', () => {
    expect(ALL.every((s) => STATUS_LABEL[s])).toBe(true)
    expect([STATUS_LABEL.review, STATUS_LABEL.preparing, STATUS_LABEL.unsure, STATUS_LABEL.filled])
      .toEqual(['Needs you', 'Filling…', 'Check if sent', 'Dry run done'])
  })
  it('colours them by what they ask of you', () => {
    expect(['submitted', 'needs_you', 'failed', 'queued'].map((s) => statusTone(s as ApplicationStatus)))
      .toEqual(['ok', 'warn', 'bad', 'muted'])
  })
  it('knows the statuses still in progress, as the server does', () => {
    expect(ACTIVE_STATUSES).toEqual(['queued', 'preparing', 'review', 'approved', 'submitting', 'needs_you'])
  })
})

describe('isNew', () => {
  it('is true for answers you have not approved before', () => {
    expect(isNew(answer({ source: 'guessed', known: false }))).toBe(true)
    expect(isNew(answer({ source: 'ai_drafted', known: false }))).toBe(true)
    expect(isNew(answer({ source: 'bank', known: false }))).toBe(true)  // an unconfirmed default
    expect(isNew(answer({ source: 'missing', known: false, value: '' }))).toBe(true)
  })
  it('is false for known answers and optional ones left blank', () => {
    expect(isNew(answer({ source: 'profile' }))).toBe(false)
    expect(isNew(answer({ source: 'blank', known: false, value: '' }))).toBe(false)
  })
  it('names where each answer came from', () => {
    expect([PROVENANCE_LABEL.ai_option, PROVENANCE_LABEL.blank]).toEqual(['AI picked', 'Left blank'])
  })
})

describe('ApplicationChip', () => {
  it('shows the status and links to the application', () => {
    render(<MemoryRouter><ApplicationChip application={{ id: 7, status: 'needs_you' }} /></MemoryRouter>)
    expect(screen.getByRole('link', { name: 'Needs you' })).toHaveAttribute('href', '/applications?open=7')
  })
})
