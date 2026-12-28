import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { ApplicationStatus, ApplicationSummary, Doing } from '@/api/types'
import { StageTrack, type StageState } from '@/components/StageTrack'
import { batchView, STAGES } from './batch'
import { clockTime, duration } from './format'

const app = (a: Partial<ApplicationSummary> & { id: number }): ApplicationSummary => ({
  job_id: a.id, job_title: `Job ${a.id}`, company: 'Acme', version_id: 1, status: 'queued', mode: 'auto', dry_run: false,
  attended: false, recipe: '', apply_url: '', needs: '', waiting_for: '', error: '', created_at: '', updated_at: '',
  submitted_at: null, heartbeat_at: null, batch: 1, turn: 1, ...a,
})

/** The one row of a batch of one, `step` being what the server says it is doing. */
function row(a: Partial<ApplicationSummary>, step?: string, seconds = 12) {
  const doing: Doing | null = step ? { id: 1, step, seconds } : null
  return batchView({ applications: [app({ id: 1, ...a })], needs_you: 0, doing })!.rows[0]
}

const stages = (s: string) => s.split(' ') as StageState[]
const SENT_AT = new Date(2026, 11, 28, 14, 2).toISOString()

describe('batchView', () => {
  it.each<[string, Partial<ApplicationSummary>, string, string, string, boolean]>([
    ['sent', { status: 'submitted', submitted_at: SENT_AT }, 'done done done', 'Sent 14:02', 'ok', false],
    ['preparing, no version', { status: 'preparing', version_id: null }, 'now todo todo', 'Filling…', 'muted', false],
    ['preparing', { status: 'preparing' }, 'done now todo', 'Filling…', 'muted', false],
    ['preparing with a fix', { status: 'preparing', needs: 'Fixing, 2 of 5' }, 'done now todo', 'Fixing, 2 of 5', 'muted', false],
    ['submitting, between steps', { status: 'submitting' }, 'done now todo', 'Sending…', 'muted', false],
    ['submitting with a fix', { status: 'submitting', needs: 'Fixing, 2 of 5' }, 'done now todo', 'Fixing, 2 of 5', 'muted', false],
    ['approved', { status: 'approved', needs: 'Busy' }, 'done done todo', 'Approved: next', 'muted', false],
    ['queued', { status: 'queued' }, 'done todo todo', 'Queued', 'muted', false],
    ['queued, no version', { status: 'queued', version_id: null }, 'todo todo todo', 'Queued', 'muted', false],
    ['queued, something to say', { status: 'queued', needs: 'The browser is busy' }, 'done todo todo', 'The browser is busy', 'muted', false],
    ['queued for a second try', { status: 'queued', turn: 3 }, 'done failed todo', 'Failed: one more try later', 'bad', true],
    ['second try, no version', { status: 'queued', turn: 3, version_id: null }, 'failed todo todo', 'Failed: one more try later', 'bad', true],
    ['approved, second try', { status: 'approved', turn: 3 }, 'done failed todo', 'Failed: one more try later', 'bad', true],
    ['review', { status: 'review' }, 'done needs todo', 'Needs you', 'warn', true],
    ['review, says what', { status: 'review', needs: '2 new answers to check' }, 'done needs todo', '2 new answers to check', 'warn', true],
    ['needs you', { status: 'needs_you', needs: 'Sign in' }, 'done needs todo', 'Sign in', 'warn', true],
    ['unsure', { status: 'unsure', needs: 'No confirmation' }, 'done done needs', 'Check if it was sent', 'warn', true],
    ['failed', { status: 'failed', error: 'The job is closed.' }, 'done failed todo', 'Stuck: The job is closed.', 'bad', true],
    ['failed, no version', { status: 'failed', version_id: null, error: 'No resume.' }, 'failed todo todo', 'Stuck: No resume.', 'bad', true],
    ['cancelled', { status: 'cancelled' }, 'done todo todo', 'Cancelled', 'muted', true],
    ['cancelled, no version', { status: 'cancelled', version_id: null }, 'todo todo todo', 'Cancelled', 'muted', true],
  ])('shows %s', (_, a, expected, text, tone, atEnd) => {
    const got = row(a)
    expect([got.stages, got.text, got.tone, got.atEnd]).toEqual([stages(expected), text, tone, atEnd])
  })

  it.each([
    ['resume', 'Building the resume'], ['start Chrome', 'Opening the browser'], ['load page', 'Opening the form'],
    ['read questions', 'Reading the form'], ['resume file', 'Making the PDF'], ['fill', 'Filling the form'],
    ['next page', 'Going to the next page'], ['submit', 'Sending'], ['captcha', 'Solving a captcha'],
    ['sign in', 'Signing in'], ['picture', 'Taking a picture of the page'],
    ['waiting for you', 'Waiting for you in the browser'], ['Claude\'s diagnosis', 'Finding out why it failed'],
    ['AI draft', 'Answering new questions'], ['AI match', 'Answering new questions'],
    ['something new', 'Filling…'],
  ])('words the step %s', (step, words) => {
    expect(row({ status: 'preparing' }, step).text).toBe(`${words} · 12 s`)
  })

  it.each([
    ['start Chrome', 'done now todo'], ['fill', 'done now todo'], ['submit', 'done done now'], ['captcha', 'done now todo'],
    ['sign in', 'done now todo'], ['waiting for you', 'done now todo'], ['picture', 'done now todo'],
    ['something new', 'done now todo'],
  ])('places a sending run in the step %s', (step, expected) => {
    expect(row({ status: 'submitting' }, step).stages).toEqual(stages(expected))
  })

  it('times what a working row needs only during a step', () => {
    expect(row({ status: 'preparing', needs: 'Fixing' }, 'fill').text).toBe('Fixing · 12 s')
    expect(row({ status: 'preparing', needs: 'Fixing' }).text).toBe('Fixing')
  })

  it('leaves the step of another application alone', () => {
    const doing = { id: 2, step: 'fill', seconds: 400 }
    const view = batchView({ applications: [app({ id: 1, status: 'preparing' })], needs_you: 0, doing })!
    expect(view.rows[0].text).toBe('Filling…')
  })

  it('says when a step makes no progress', () => {
    const at = (seconds: number, step = 'fill', needs = '') => {
      const got = row({ status: 'preparing', needs }, step, seconds)
      return [got.text, got.tone]
    }
    expect(at(299)).toEqual(['Filling the form · 4 min', 'muted'])
    expect(at(300)).toEqual(['No progress for 5 min', 'warn'])
    expect(at(540, 'fill', 'Fixing')).toEqual(['No progress for 9 min', 'warn'])
    expect(at(360, 'something new')).toEqual(['No progress for 6 min', 'warn'])
    expect(at(540, 'waiting for you')).toEqual(['Waiting for you in the browser · 9 min', 'muted'])
  })

  it('puts the rows in the order of the queue', () => {
    const list = [
      app({ id: 1, status: 'failed', turn: 3 }), app({ id: 2, status: 'review' }), app({ id: 3, status: 'queued', turn: 3 }),
      app({ id: 4, status: 'queued', turn: 2 }), app({ id: 5, status: 'queued', turn: 1 }), app({ id: 6, status: 'approved' }),
      app({ id: 7, status: 'preparing' }), app({ id: 8, status: 'submitted', submitted_at: '2026-12-28T12:05:00Z' }),
      app({ id: 9, status: 'submitted', submitted_at: '2026-12-28T12:01:00Z' }), app({ id: 10, status: 'cancelled' }),
    ]
    const view = batchView({ applications: list, needs_you: 0, doing: null })!
    expect(view.rows.map((r) => r.id)).toEqual([9, 8, 7, 6, 5, 4, 3, 2, 1, 10])
    expect(view.rows.filter((r) => r.atEnd).map((r) => r.id)).toEqual([3, 2, 1, 10])
    expect([view.sent, view.needsYou, view.running, view.queued]).toEqual([2, 2, true, [3, 4, 5, 6]])
  })

  it('takes the oldest first within a turn', () => {
    const list = [app({ id: 3 }), app({ id: 2 }), app({ id: 1, turn: 2 })]
    expect(batchView({ applications: list, needs_you: 0, doing: null })!.rows.map((r) => r.id)).toEqual([2, 3, 1])
  })

  it('takes second tries by id, approved or queued, and stops the last one first', () => {
    const list = [app({ id: 5, status: 'approved', turn: 3 }), app({ id: 3, status: 'queued', turn: 3 })]
    const view = batchView({ applications: list, needs_you: 0, doing: null })!
    expect([view.rows.map((r) => r.id), view.queued]).toEqual([[3, 5], [5, 3]])
  })

  it('takes approved ones by turn, then id', () => {
    const list = [app({ id: 1, status: 'approved', turn: 2 }), app({ id: 2, status: 'approved', turn: 1 })]
    const view = batchView({ applications: list, needs_you: 0, doing: null })!
    expect([view.rows.map((r) => r.id), view.queued]).toEqual([[2, 1], [1, 2]])
  })

  it.each<[ApplicationStatus, boolean, number]>([
    ['queued', true, 0], ['preparing', true, 0], ['approved', true, 0], ['submitting', true, 0], ['submitted', false, 0],
    ['review', false, 1], ['needs_you', false, 1], ['unsure', false, 1], ['failed', false, 1], ['cancelled', false, 0],
  ])('counts a %s one', (status, running, needsYou) => {
    const view = batchView({ applications: [app({ id: 1, status })], needs_you: 0, doing: null })!
    expect([view.running, view.needsYou]).toEqual([running, needsYou])
  })

  it('shows the newest batch only', () => {
    const list = [app({ id: 4, batch: null, turn: 0 }), app({ id: 3, batch: 2 }), app({ id: 2, batch: 2 }), app({ id: 1 })]
    const view = batchView({ applications: list, needs_you: 0, doing: null })!
    expect([view.number, view.rows.map((r) => r.id)]).toEqual([2, [2, 3]])
    expect(view.rows[0]).toMatchObject({ title: 'Job 2', company: 'Acme' })
    expect(batchView({ applications: [app({ id: 4, batch: null })], needs_you: 0, doing: null })).toBeNull()
  })
})

describe('StageTrack', () => {
  it('reads the stages out in words', () => {
    const states: StageState[] = ['done', 'needs', 'todo']
    render(<StageTrack stages={STAGES.map((label, i) => ({ label, state: states[i] }))} />)
    expect(screen.getAllByRole('img').map((e) => e.getAttribute('aria-label')))
      .toEqual(['Resume: done', 'Form: needs you', 'Send: not yet'])
  })
  it('has a word for every state', () => {
    render(<StageTrack stages={[{ label: 'A', state: 'now' }, { label: 'B', state: 'failed' }]} />)
    expect(screen.getByRole('img', { name: 'A: under way' })).toBeTruthy()
    expect(screen.getByRole('img', { name: 'B: failed' })).toBeTruthy()
  })
})

describe('times', () => {
  it('counts seconds up to a minute, then whole minutes', () => {
    expect([0, 12, 59, 60, 119, 600].map(duration)).toEqual(['0 s', '12 s', '59 s', '1 min', '1 min', '10 min'])
  })
  it('tells the time of day', () => {
    expect(clockTime(SENT_AT)).toBe('14:02')
  })
})
