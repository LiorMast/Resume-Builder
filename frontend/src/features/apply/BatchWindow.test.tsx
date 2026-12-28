import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from 'react-router'
import { toast } from 'sonner'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useApplications } from '@/api/hooks'
import type { ApplicationSummary, Doing } from '@/api/types'
import { openBatchWindow } from '@/lib/batchWindow'
import { application, renderAt, stubApi, stubPhone } from '@/test-phone'
import { BatchWindow } from './BatchWindow'

const SENT = application({
  id: 1, job_title: 'Backend Dev', status: 'submitted', submitted_at: new Date(2026, 11, 28, 14, 2).toISOString(),
})
const QUEUED = application({ id: 2, job_title: 'Data Analyst', company: 'Globex', version_id: null })
const WAITING = application({ id: 3, job_title: 'DevOps', company: 'Initech', status: 'review', needs: '2 new answers to check' })

let applications: ApplicationSummary[]
let doing: Doing | null
/** The batches asked to be stopped. */
let stopped: number[]
/** What the server says to that when it isn't yes. */
let refusal: Response | null

beforeEach(() => {
  vi.stubGlobal('matchMedia', (media: string) => ({ media, matches: false, addEventListener() {}, removeEventListener() {} }))
  applications = [SENT, QUEUED, WAITING]
  doing = null
  stopped = []
  refusal = null
  stubApi((path, _, method) => {
    if (path === '/applications') return { applications, needs_you: 0, doing }
    const batch = Number(path.match(/^\/batches\/(\d+)\/stop$/)?.[1])
    if (!batch || method !== 'POST') return undefined
    stopped.push(batch)
    if (refusal) return refusal
    applications = applications.map((a) => (a.batch === batch && a.status === 'queued' ? { ...a, status: 'cancelled' } : a))
    return {}
  })
})
afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

/** Where the app is, once it has the applications. */
function Path() {
  const { pathname, search } = useLocation()
  return useApplications().data && <output>{pathname + search}</output>
}
/** Opens the app, as a new visit does: only what the browser keeps is left of the one before. */
async function visit(list = applications) {
  cleanup()
  applications = list
  renderAt('/', <><div data-testid="batch"><BatchWindow /></div><Path /></>)
  await screen.findByText('/')
}
const line = () => screen.getByRole('button', { name: /^Batch:/ })
const opened = () => within(screen.getByRole('region', { name: 'Batch' }))
const nothing = () => expect(screen.getByTestId('batch')).toBeEmptyDOMElement()
const press = (name: string) => fireEvent.click(opened().getByRole('button', { name }))
async function confirmStop() {
  press('Stop')
  const dialog = within(await screen.findByRole('dialog', { name: 'Stop the batch?' }))
  dialog.getByText('The jobs still queued are cancelled. The one running is left to finish.')
  expect(stopped).toEqual([])  // it asks first
  fireEvent.click(dialog.getByRole('button', { name: 'Stop' }))
}

it('shows nothing without a batch', async () => {
  await visit([application({ id: 1, batch: null })])
  nothing()
})

it('is one line at first, which opens and minimizes', async () => {
  await visit()
  expect(line()).toHaveTextContent('Batch: 1 of 3 done · 1 needs you')
  expect(screen.queryByRole('region', { name: 'Batch' })).toBeNull()
  fireEvent.click(line())
  opened().getByText('Batch · 3 jobs')
  opened().getByText('1 sent · 1 at the end')
  press('Minimize')
  line()
  expect(screen.queryByRole('region', { name: 'Batch' })).toBeNull()
})

it('counts how many need you, and says nothing of what there is none of', async () => {
  await visit([WAITING, application({ id: 4, status: 'failed' })])
  expect(line()).toHaveTextContent('Batch: 0 of 2 done · 2 need you')
  await visit([QUEUED])
  expect(line()).toHaveTextContent(/^Batch: 0 of 1 done$/)
  fireEvent.click(line())
  opened().getByText('Batch · 1 job')
  opened().getByText('0 sent')
  expect(opened().queryByText('End of the queue')).toBeNull()
})

it('lists each job with its stages and state, the end of the queue apart, and links to its application', async () => {
  openBatchWindow()
  await visit()
  const read = opened().getAllByRole('listitem').map((row) => {
    const [stages, text] = [within(row).getAllByRole('img').map((s) => s.getAttribute('aria-label')), row.textContent]
    return [text, ...stages]
  })
  expect(read).toEqual([
    ['Backend Dev · AcmeSent 14:02', 'Resume: done', 'Form: done', 'Send: done'],
    ['Data Analyst · GlobexQueued', 'Resume: not yet', 'Form: not yet', 'Send: not yet'],
    ['End of the queueDevOps · Initech2 new answers to check', 'Resume: done', 'Form: needs you', 'Send: not yet'],
  ])
  const row = opened().getByRole('link', { name: /DevOps/ })
  expect(row.title).toContain('2 new answers to check')
  fireEvent.click(row)
  await screen.findByText('/applications?open=3')
  opened()  // it stays open beside the page
})

it('says what the running job is at, and for how long', async () => {
  doing = { id: 5, step: 'fill', seconds: 75 }
  openBatchWindow()
  await visit([application({ id: 5, status: 'preparing' })])
  const row = opened().getByRole('link', { name: /Job 5/ })
  expect(row).toHaveTextContent(/Filling the form · 1 min$/)
  expect(row.title).toBe('Job 5 · Acme\nFilling the form · 1 min')
})

it('can be closed once nothing runs, until the batch runs again', async () => {
  openBatchWindow()
  await visit()
  expect(opened().queryByRole('button', { name: 'Close' })).toBeNull()
  await visit([SENT, WAITING])
  expect(opened().queryByRole('button', { name: 'Stop' })).toBeNull()
  press('Close')
  nothing()
  await visit([SENT, QUEUED, WAITING])
  line()
  await visit([SENT, WAITING])
  line()  // how the new run ended is still to be seen
})

it('shows a new batch after the last one was closed', async () => {
  openBatchWindow()
  await visit([SENT])
  press('Close')
  await visit([SENT, application({ id: 5, batch: 2, status: 'failed' })])
  line()
})

it('is opened from elsewhere in the app, closed or not', async () => {
  openBatchWindow()
  await visit([SENT])
  press('Close')
  act(openBatchWindow)
  opened().getByText('Batch · 1 job')
})

it('stops the batch in one go, after asking, and shows what became of it', async () => {
  const error = vi.spyOn(toast, 'error')
  openBatchWindow()
  await visit([application({ id: 5, batch: 4, status: 'preparing' }), application({ id: 6, batch: 4 }),
    application({ id: 7, batch: 4, turn: 3 }), application({ id: 8, batch: 3 })])
  await confirmStop()
  await waitFor(() => expect(opened().getAllByText('Cancelled')).toHaveLength(2))  // the list was asked for again
  expect(stopped).toEqual([4])
  expect(error).not.toHaveBeenCalled()
})

it('says so once when it could not be stopped', async () => {
  const error = vi.spyOn(toast, 'error')
  refusal = new Response(JSON.stringify({ error: 'The server had a problem.' }), { status: 500 })
  openBatchWindow()
  await visit()
  await confirmStop()
  await waitFor(() => expect(error).toHaveBeenCalled())
  expect(error.mock.calls).toEqual([['The server had a problem.']])
  expect(stopped).toEqual([1])
})

it('cannot be stopped again while it is being stopped', async () => {
  openBatchWindow()
  await visit()
  stubApi(() => undefined)  // the server takes its time
  await confirmStop()
  await waitFor(() => expect(opened().getByRole('button', { name: 'Stop' })).toBeDisabled())
})

it('has nothing to stop when only the running one is left', async () => {
  openBatchWindow()
  await visit([SENT, application({ id: 5, status: 'preparing' })])
  expect(opened().getByRole('button', { name: 'Stop' })).toBeDisabled()
})

it('opens a drawer from its line on a phone, which goes when you pick a job', async () => {
  stubPhone()
  await visit()
  fireEvent.click(line())
  const drawer = within(await screen.findByRole('dialog', { name: 'Batch · 3 jobs' }))
  drawer.getByText('1 sent · 1 at the end')
  drawer.getByRole('button', { name: 'Stop' })
  fireEvent.click(drawer.getByRole('link', { name: /DevOps/ }))
  await screen.findByText('/applications?open=3')
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Batch · 3 jobs' })).toBeNull())
  line()
})

it('can be closed from the drawer too', async () => {
  stubPhone()
  openBatchWindow()
  await visit([SENT, WAITING])
  fireEvent.click(await screen.findByRole('button', { name: 'Close the batch' }))
  await waitFor(nothing)
})
