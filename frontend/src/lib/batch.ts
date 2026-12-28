// What the batch window shows, worked out from the applications list the app already asks for.
import type { ApplicationList, ApplicationStatus, ApplicationSummary, Doing } from '@/api/types'
import type { Tone } from '@/components/Pill'
import type { StageState } from '@/components/StageTrack'
import { STATUS_LABEL, statusTone } from './apply'
import { clockTime, duration } from './format'

export const STAGES = ['Resume', 'Form', 'Send']

export interface BatchRow {
  id: number
  title: string
  company: string
  stages: StageState[]
  text: string
  /** How long the step under way has taken; '' when there is none. Apart from the text, so that it is never cut off. */
  time: string
  tone: Tone
  /** At the end of the queue: a second try, one that needs you, or one that is over without being sent. */
  atEnd: boolean
}

export interface BatchView {
  number: number
  rows: BatchRow[]
  sent: number
  needsYou: number
  running: boolean
  /** A job still waits for its turn, so Stop has something to cancel. */
  queued: boolean
}

/** The groups of the queue, in the order they are listed. */
const PLACE = { sent: 0, working: 1, approved: 2, queued: 3, secondTry: 4, needsYou: 5, failed: 6, over: 7 }
const SECOND_TRY = 3 // the turn
const WAITING: ApplicationStatus[] = ['queued', 'approved'] // for their turn
const RUNNING: ApplicationStatus[] = [...WAITING, 'preparing', 'submitting']
const NEEDS_YOU: ApplicationStatus[] = ['review', 'needs_you', 'unsure', 'failed']

const STEP_WORDS: Record<string, string> = {
  resume: 'Building the resume', 'start Chrome': 'Opening the browser', 'load page': 'Opening the form',
  'read questions': 'Reading the form', 'resume file': 'Making the PDF', fill: 'Filling the form',
  'next page': 'Going to the next page', submit: 'Sending', captcha: 'Solving a captcha', 'sign in': 'Signing in',
  picture: 'Taking a picture of the page', 'waiting for you': 'Waiting for you in the browser',
  'Claude\'s diagnosis': 'Finding out why it failed',
}
const STALLED = 300 // seconds

type Said = Pick<BatchRow, 'text' | 'time' | 'tone'>

/** What a row says while it is worked on: what it needs or the step under way, and the step's time. */
function working(app: ApplicationSummary, doing: Doing | null): Said {
  if (doing && doing.seconds >= STALLED && doing.step !== 'waiting for you') {
    return { text: `No progress for ${duration(doing.seconds)}`, time: '', tone: 'warn' }
  }
  const step = doing && (doing.step.startsWith('AI ') ? 'Answering new questions' : STEP_WORDS[doing.step])
  const time = doing ? duration(doing.seconds) : ''
  return { text: app.needs || step || STATUS_LABEL[app.status], time, tone: 'muted' }
}

type Shown = Said & { stages: StageState[]; place: number }

function shown(app: ApplicationSummary, doing: Doing | null): Shown {
  const { status, needs } = app
  const resume: StageState = app.version_id ? 'done' : 'todo'
  const failed: StageState[] = app.version_id ? ['done', 'failed', 'todo'] : ['failed', 'todo', 'todo']
  const rest = (place: number, stages: StageState[], text: string, tone: Tone = statusTone(status)): Shown =>
    ({ place, stages, text, time: '', tone })
  if (WAITING.includes(status) && app.turn === SECOND_TRY) {
    return rest(PLACE.secondTry, failed, 'Failed: one more try later', 'bad')
  }
  switch (status) {
    case 'submitted':
      return rest(PLACE.sent, ['done', 'done', 'done'], `${STATUS_LABEL.submitted} ${clockTime(app.submitted_at!)}`)
    case 'preparing':
      return { place: PLACE.working, stages: app.version_id ? ['done', 'now', 'todo'] : ['now', 'todo', 'todo'],
        ...working(app, doing) }
    case 'submitting': // the form is filled again before it is sent
      return { place: PLACE.working, stages: doing?.step === 'submit' ? ['done', 'done', 'now'] : ['done', 'now', 'todo'],
        ...working(app, doing) }
    case 'approved':
      return rest(PLACE.approved, ['done', 'done', 'todo'], 'Approved: next')
    case 'queued':
      return rest(PLACE.queued, [resume, 'todo', 'todo'], needs || STATUS_LABEL.queued)
    case 'review':
    case 'needs_you':
      return rest(PLACE.needsYou, ['done', 'needs', 'todo'], needs || STATUS_LABEL.needs_you)
    case 'unsure':
      return rest(PLACE.needsYou, ['done', 'done', 'needs'], 'Check if it was sent')
    case 'failed':
      return rest(PLACE.failed, failed, `Stuck: ${app.error}`)
    default: // cancelled (a batch has no dry runs)
      return rest(PLACE.over, [resume, 'todo', 'todo'], STATUS_LABEL[status])
  }
}

/** Where a row stands within its group: sent ones as they were sent, those waiting to run by turn (as the worker takes
 * them), the rest oldest first. */
function within(app: ApplicationSummary): number {
  if (app.status === 'submitted') return Date.parse(app.submitted_at!)
  return WAITING.includes(app.status) ? app.turn : 0
}

/** The newest batch as the window shows it; null when there is none. */
export function batchView({ applications, doing }: ApplicationList): BatchView | null {
  const numbers = applications.flatMap((a) => (a.batch === null ? [] : [a.batch]))
  if (!numbers.length) return null
  const number = Math.max(...numbers)
  const entries = applications.filter((a) => a.batch === number)
    .map((app) => ({ app, ...shown(app, doing?.id === app.id ? doing : null) }))
    .sort((a, b) => a.place - b.place || within(a.app) - within(b.app) || a.app.id - b.app.id)
  return {
    number,
    rows: entries.map(({ app, place, stages, text, time, tone }) => ({
      id: app.id, title: app.job_title, company: app.company, stages, text, time, tone, atEnd: place >= PLACE.secondTry,
    })),
    sent: entries.filter(({ app }) => app.status === 'submitted').length,
    needsYou: entries.filter(({ app }) => NEEDS_YOU.includes(app.status)).length,
    running: entries.some(({ app }) => RUNNING.includes(app.status)),
    queued: entries.some(({ app }) => WAITING.includes(app.status)),
  }
}
