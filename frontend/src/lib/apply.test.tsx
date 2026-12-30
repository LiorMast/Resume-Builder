import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import type { Answer, ApplicationStatus, BankField, MacroStep, Question } from '@/api/types'
import { ApplicationChip } from '@/features/apply/ApplicationChip'
import { ACTIVE_STATUSES, addField, approvalPayload, bucket, canApprove, canDelete, defaultPattern, fieldKey, isNew, lastClick,
  targetText, valueParts, PROVENANCE_LABEL, provenanceTone, siteLabel, STATUS_LABEL, statusTone, triesText } from './apply'

const ALL: ApplicationStatus[] = ['queued', 'preparing', 'review', 'approved', 'submitting', 'submitted', 'unsure',
  'needs_you', 'filled', 'failed', 'cancelled']

const answer = (a: Partial<Answer>): Answer => ({ qid: 'q', value: 'x', field: '', source: 'bank', known: true, save: '', ...a })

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
  it('names the site by its recipe', () => {
    expect(['greenhouse', 'alljobs', 'ness', 'elbit', 'ibi', 'sela', 'bylith', 'generic', 'recorded:alljobs-macro', ''].map((r) => siteLabel(r))).toEqual(['Greenhouse', 'AllJobs', 'Ness', 'Elbit', 'IBI', 'Sela', 'Bylith', 'Any other page', 'alljobs-macro', '—'])
  })
  it('names a recorded macro by the name you gave it', () => {
    const recipes = { builtin: [], recorded: [{ key: 'recorded:alljobs', name: 'AllJobs – send CV', trusted: false, pattern: '',
      steps: [], submit_step: 0, created_at: '' }] }
    expect(siteLabel('recorded:alljobs', recipes)).toBe('AllJobs – send CV')
  })
  it('knows the statuses still in progress, as the server does', () => {
    expect(ACTIVE_STATUSES).toEqual(['queued', 'preparing', 'review', 'approved', 'submitting', 'needs_you'])
  })
})

describe('triesText', () => {
  it('says what a failed application goes through', () => {
    expect([[3, 1], [2, 1], [1, 1], [3, 0], [0, 0]].map(([all, code]) => triesText(all, code))).toEqual([
      '2 tries with repair steps, then 1 with rewritten code.', '1 try with repair steps, then 1 with rewritten code.',
      '1 try with rewritten code.', '3 tries with repair steps.', 'A failed application is diagnosed, but not tried again.',
    ])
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

describe('provenanceTone', () => {
  it('is green only for answers filled without asking', () => {
    expect(provenanceTone(answer({ source: 'bank', known: true }))).toBe('ok')
    expect(provenanceTone(answer({ source: 'file', known: true }))).toBe('ok')
  })

  it('is amber for anything still to check, an unconfirmed bank default included', () => {
    expect(provenanceTone(answer({ source: 'bank', known: false }))).toBe('warn')
    expect(provenanceTone(answer({ source: 'ai_drafted', known: false }))).toBe('warn')
  })

  it('is red when a required answer is missing and grey when left blank', () => {
    expect(provenanceTone(answer({ source: 'missing', known: false, value: '' }))).toBe('bad')
    expect(provenanceTone(answer({ source: 'blank', known: false, value: '' }))).toBe('muted')
  })
})

describe('ApplicationChip', () => {
  it('shows the status and links to the application', () => {
    render(<MemoryRouter><ApplicationChip application={{ id: 7, status: 'needs_you' }} /></MemoryRouter>)
    expect(screen.getByRole('link', { name: 'Needs you' })).toHaveAttribute('href', '/applications?open=7')
  })
})

const question = (id: string, kind: Question['kind'] = 'text', required = true): Question =>
  ({ id, label: id, kind, required, options: [], name: id, accept: '', locator: `#${id}` })

describe('approving answers', () => {
  const questions = [question('name'), question('why', 'long_text'), question('notice'), question('extra', 'text', false)]
  const answers = [
    answer({ qid: 'name', value: 'Dana Levi', source: 'profile' }),
    answer({ qid: 'why', value: 'Because', source: 'ai_drafted', known: false }),
    answer({ qid: 'notice', value: '', source: 'missing', known: false }),
    answer({ qid: 'extra', value: '', source: 'blank', known: false }),
  ]
  it('keeps new answers in the bank, long texts for this job only', () => {
    expect(approvalPayload(questions, answers, {}).answers).toEqual([
      { qid: 'name', value: 'Dana Levi', save: '' }, { qid: 'why', value: 'Because', save: 'job' },
      { qid: 'notice', value: '', save: 'bank' }, { qid: 'extra', value: '', save: '' }])
  })
  it('takes your edits and where to keep them', () => {
    const edits = { notice: { value: '30 days' }, why: { value: 'Edited', save: 'bank' as const }, extra: { value: 'Hi' } }
    expect(approvalPayload(questions, answers, edits).answers).toEqual([
      { qid: 'name', value: 'Dana Levi', save: '' }, { qid: 'why', value: 'Edited', save: 'bank' },
      { qid: 'notice', value: '30 days', save: 'bank' }, { qid: 'extra', value: 'Hi', save: 'bank' }])
  })
  it('waits until every required question has an answer', () => {
    expect(canApprove(questions, answers, {})).toBe(false)
    expect(canApprove(questions, answers, { notice: { value: '  ' } })).toBe(false)
    expect(canApprove(questions, answers, { notice: { value: '30 days' } })).toBe(true)
  })
})

describe('field bank', () => {
  const field = (f: Partial<BankField>): BankField => ({
    key: 'k', label: 'K', aliases: [], kind: 'text', value: '', source: 'own', sensitive: false, confirmed: false,
    questions: [], resolved: '', missing: true, ...f,
  })

  it('makes a key from a label the way the server does, numbering taken ones', () => {
    expect(fieldKey('Expected salary (ILS)', [])).toBe('expected_salary_ils')
    expect(fieldKey('Expected salary (ILS)', ['expected_salary_ils'])).toBe('expected_salary_ils_2')
    expect(fieldKey('Expected salary (ILS)', ['expected_salary_ils', 'expected_salary_ils_2'])).toBe('expected_salary_ils_3')
  })

  it('keeps Hebrew letters in a key', () => {
    expect(fieldKey('ציפיות שכר', [])).toBe('ציפיות_שכר')
  })

  it('falls back to "field" for a label with no letters', () => {
    expect(fieldKey('???', [])).toBe('field')
  })

  it('adds an empty, unconfirmed field of its own with a fresh key', () => {
    const fields = [field({ key: 'notice_period' })]
    const added = addField(fields, ' Notice period ', 'number')
    expect(added).toHaveLength(2)
    expect(added[1]).toMatchObject({ key: 'notice_period_2', label: 'Notice period', kind: 'number', value: '',
      source: 'own', confirmed: false, missing: true })
  })

  it('lets only own fields be deleted, never the resume or cover letter', () => {
    expect(canDelete(field({ key: 'salary' }))).toBe(true)
    expect(canDelete(field({ key: 'email', source: 'profile:basics.email' }))).toBe(false)
    expect(canDelete(field({ key: 'resume', kind: 'file' }))).toBe(false)
    expect(canDelete(field({ key: 'cover_letter', kind: 'long_text' }))).toBe(false)
  })
})

describe('site macros', () => {
  const step = (s: Partial<MacroStep>): MacroStep => ({ action: 'click', page: 'page', frames: [], target: [], value: '', ...s })

  it('suggests the recorded host as the pattern', () => {
    expect(defaultPattern('https://www.alljobs.co.il/SearchResultsGuest.aspx?page=1&position=1234')).toBe('www.alljobs.co.il/*')
    expect(defaultPattern('not a url')).toBe('')
  })

  it('finds the last click, or -1', () => {
    expect(lastClick([step({ action: 'goto' }), step({}), step({ action: 'fill' }), step({}), step({ action: 'wait' })])).toBe(3)
    expect(lastClick([step({ action: 'goto' })])).toBe(-1)
  })

  it('names a target the way a person would find it', () => {
    expect(targetText(step({ target: [{ by: 'role', value: 'button', name: 'שלח קורות חיים' }] }))).toBe('button “שלח קורות חיים”')
    expect(targetText(step({ frames: ['#apply-frame'], target: [{ by: 'label', value: 'City' }] }))).toBe('“City” in frame #apply-frame')
    expect(targetText(step({ target: [{ by: 'css', value: 'div', has_text_re: '^Notice$' }, { by: 'role', value: 'textbox', nth: 1 }] })))
      .toBe('div with “^Notice$” › textbox #2')
  })

  it('splits a value into text and field placeholders', () => {
    expect(valueParts('Hi {{first_name}}, {{email}}!')).toEqual([
      { text: 'Hi ' }, { field: 'first_name' }, { text: ', ' }, { field: 'email' }, { text: '!' }])
    expect(valueParts('')).toEqual([])
  })
})
