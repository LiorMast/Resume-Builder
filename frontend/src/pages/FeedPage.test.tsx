import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { toast } from 'sonner'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { type FeedQuery, useApplications, useJobs } from '@/api/hooks'
import type { ApplyMode, BatchStarted, FeedResult, FeedSearch } from '@/api/types'
import { renderAt, stubApi, stubPc, stubPhone } from '@/test-phone'
import { FeedPage } from './FeedPage'

const result = (n: number) => ({
  job: { id: `j${n}`, title: `Job ${n}`, company: 'Acme', location: 'Haifa', description: `What job ${n} is about.`, source: 'greenhouse', url: '', also_at: [], min_years: null },
  score: { percent: 80, tier: 'high', matched: ['Python'], missing: ['Go'], role: '', recommended: false },
  status: '',
}) as unknown as FeedResult
let asked: FeedQuery[] = []
/** The batches sent, and what the server says to one: a `Response` goes out as it is. */
let sent: unknown[]
let batch: BatchStarted | Response
let mode: ApplyMode
/** What the server says to a change of a posting's status. */
let statusAnswer: object
/** How often the applications and jobs were asked for. */
let loaded: Record<string, number>

beforeEach(() => {
  stubPhone()
  asked = []
  localStorage.clear()  // the filters are kept across visits
  sent = []
  batch = { batch: 1, added: 2, left_out: [] }
  mode = 'auto'
  statusAnswer = {}
  loaded = {}
  stubApi((path, json) => {
    if (path === '/apply/settings') return { mode }
    if (path === '/batches') { sent.push(json); return batch }
    if (path === '/feed/status') return statusAnswer
    if (path === '/applications' || path === '/jobs') {
      loaded[path] = (loaded[path] ?? 0) + 1
      return path === '/jobs' ? [] : { applications: [], needs_you: 0, doing: null }
    }
    if (path !== '/feed/search') return undefined
    const q = json as FeedQuery
    asked.push(q)
    return {
      results: [result(2 * q.page + 1), result(2 * q.page + 2)], page: q.page, n_pages: 2, total: 4, base_total: 4, hidden: 0, pool_size: 9, n_companies: 3,
      counts: {}, years: { stated: 0, unknown: 0 }, facets: q.facets, active: [], fetched_at: '', errors: {}, has_roles: true, can_score: true,
    } as unknown as FeedSearch
  })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const titles = () => screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)

it('adds the next jobs below the ones shown, until there are no more', async () => {
  renderAt('/', <FeedPage />)
  await screen.findByText('Job 1')
  expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Show more jobs' }))
  await screen.findByText('Job 4')
  expect(titles()).toEqual(['Job 1', 'Job 2', 'Job 3', 'Job 4'])
  expect(asked.map((q) => q.page)).toEqual([0, 1])
  expect(screen.queryByRole('button', { name: 'Show more jobs' })).toBeNull()
})

it('loads them by itself near the end of the list', async () => {
  let reach = () => {}
  vi.stubGlobal('IntersectionObserver', class {
    constructor(seen: (entries: { isIntersecting: boolean }[]) => void) { reach = () => seen([{ isIntersecting: true }]) }
    observe() {}
    disconnect() {}
  })
  renderAt('/', <FeedPage />)
  await screen.findByText('Job 1')
  expect(asked).toHaveLength(1)
  reach()
  await screen.findByText('Job 4')
})

it('filters from a drawer that says how many jobs are left', async () => {
  renderAt('/', <FeedPage />)
  await screen.findByText('Job 1')
  expect(screen.queryByText('Skills and technologies')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Filters' }))
  const drawer = within(await screen.findByRole('dialog', { name: 'Filters' }))
  fireEvent.change(drawer.getByLabelText('Posted'), { target: { value: 'week' } })
  await waitFor(() => expect(asked.at(-1)!.facets.window).toBe('week'))
  fireEvent.click(await drawer.findByRole('button', { name: 'Show 4 jobs' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  screen.getByRole('button', { name: 'Filters, 1 set' })
})

it('opens a job’s description on a tap', async () => {
  renderAt('/', <FeedPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Job 2' }))
  const drawer = within(await screen.findByRole('dialog', { name: 'Job 2' }))
  drawer.getByText('What job 2 is about.')
  drawer.getByRole('button', { name: 'Tailor resume' })
})

const box = (n: number) => screen.getByRole('checkbox', { name: `Tick Job ${n}` })
const tick = async (n: number) => fireEvent.click(await screen.findByRole('checkbox', { name: `Tick Job ${n}` }))
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const stored = () => localStorage.getItem('rb.batch.window')
const windowOpen = () => expect(JSON.parse(stored()!)).toEqual({ small: false, closed: null })

/** Presses the bar's Send, and gives the question it asks. */
async function ask(n: number) {
  press(`Send ${n}`)
  return within(await screen.findByRole('dialog', { name: n === 1 ? 'Send 1 application?' : `Send ${n} applications?` }))
}
const send = async (n: number) => fireEvent.click((await ask(n)).getByRole('button', { name: `Send ${n}` }))

/** An answer the server is still working on, until `give` is called. */
function held() {
  let give: (body: unknown) => void = () => {}
  const response = new Response(new ReadableStream({
    start(c) { give = (body) => { c.enqueue(new TextEncoder().encode(JSON.stringify(body))); c.close() } },
  }))
  return { response, give: (body: unknown) => give(body) }
}

/** The feed with what else asks for applications and jobs, and a way to leave it. */
function App() {
  useApplications()
  useJobs()
  const [there, setThere] = useState(true)
  return <><button onClick={() => setThere(false)}>Leave</button>{there && <FeedPage />}</>
}

it('keeps the ticks over pages and filters, and sends them in the order ticked', async () => {
  stubPc()
  renderAt('/', <App />)
  await screen.findByText('Job 1')
  expect(screen.queryByText(/ticked$/)).toBeNull()
  press('Next')
  await tick(3)
  press('Previous')
  await tick(1)
  press('Next')
  await waitFor(() => expect(box(3)).toBeChecked())
  press('Previous')
  await waitFor(() => expect(box(1)).toBeChecked())
  fireEvent.change(screen.getByPlaceholderText('Title, company or any word in the posting'), { target: { value: 'python' } })
  await waitFor(() => expect(asked.at(-1)!.facets.query).toBe('python'))
  screen.getByText('2 ticked')

  const before = { ...loaded }
  const dialog = await ask(2)
  dialog.getByText('The app builds a resume for each posting and sends it without showing it to you first. A job that needs you waits at the end of the queue. Keep this computer on until the batch is done.')
  expect(sent).toEqual([])  // it asks first
  fireEvent.click(dialog.getByRole('button', { name: 'Send 2' }))
  await waitFor(() => expect(screen.queryByText('2 ticked')).toBeNull())
  expect(sent).toEqual([{ postings: ['j3', 'j1'] }])
  expect(box(1)).not.toBeChecked()
  windowOpen()
  await waitFor(() => expect(loaded['/applications']).toBeGreaterThan(before['/applications']))
  await waitFor(() => expect(loaded['/jobs']).toBeGreaterThan(before['/jobs']))
})

it('unticks one by one or all at once', async () => {
  stubPc()
  renderAt('/', <FeedPage />)
  await tick(1)
  await tick(2)
  screen.getByText('2 ticked')
  await tick(2)
  screen.getByText('1 ticked')
  press('Clear')
  expect(box(1)).not.toBeChecked()
  expect(screen.queryByText(/ticked$/)).toBeNull()
})

it('says that every application stops for you in Review mode', async () => {
  stubPc()
  mode = 'review'
  renderAt('/', <FeedPage />)
  await tick(1)
  const dialog = await ask(1)
  await dialog.findByText('Your setting is Review, so every application stops for you before it is sent. Keep this computer on until the batch is done.')
})

it('names what was left out until you close it, and opens no window when nothing was added', async () => {
  stubPc()
  const warned = vi.spyOn(toast, 'warning')
  batch = {
    batch: null, added: 0, left_out: [
      { title: 'Job 1', company: 'Acme', reason: 'Already sent.' },
      { title: 'Job 2', company: '', reason: 'It has no link to apply at.' },
      { title: '', company: '', reason: 'It is no longer in the feed.' },
    ],
  }
  renderAt('/', <App />)
  await tick(1)
  await tick(2)
  const before = { ...loaded }
  await send(2)
  await waitFor(() => expect(warned).toHaveBeenCalled())
  await waitFor(() => expect(screen.queryByText('2 ticked')).toBeNull())
  expect(box(1)).not.toBeChecked()
  await waitFor(() => expect(loaded['/applications']).toBeGreaterThan(before['/applications']))
  await waitFor(() => expect(loaded['/jobs']).toBeGreaterThan(before['/jobs']))
  const [title, options] = warned.mock.calls[0]
  expect(title).toBe('3 left out')
  expect(options).toMatchObject({ duration: Infinity, closeButton: true })
  cleanup()
  render(<>{options!.description as React.ReactNode}</>)
  expect(screen.getAllByRole('listitem').map((li) => li.textContent))
    .toEqual(['Job 1, Acme: Already sent.', 'Job 2: It has no link to apply at.', 'It is no longer in the feed.'])
  expect(stored()).toBeNull()
})

it('keeps the ticks when the server refuses', async () => {
  stubPc()
  const failed = vi.spyOn(toast, 'error')
  batch = new Response(JSON.stringify({ error: 'Fill in your profile first.' }), { status: 409 })
  renderAt('/', <FeedPage />)
  await tick(1)
  await send(1)
  await waitFor(() => expect(failed).toHaveBeenCalledWith('Fill in your profile first.'))
  screen.getByText('1 ticked')
  expect(box(1)).toBeChecked()
  expect(stored()).toBeNull()
})

it('can’t send again while a batch is under way, and finishes it after you left the feed', async () => {
  stubPc()
  const answer = held()
  batch = answer.response
  renderAt('/', <App />)
  await tick(1)
  await send(1)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Send 1' })).toBeDisabled())
  press('Clear')
  await tick(2)
  expect(screen.getByRole('button', { name: 'Send 1' })).toBeDisabled()
  press('Leave')
  const before = loaded['/applications']
  answer.give({ batch: 1, added: 1, left_out: [] })
  await waitFor(windowOpen)
  await waitFor(() => expect(loaded['/applications']).toBeGreaterThan(before))
  expect(sent).toHaveLength(1)
})

it('unticks a posting you remove from the feed', async () => {
  stubPc()
  renderAt('/', <FeedPage />)
  await tick(1)
  await tick(2)
  fireEvent.click(screen.getAllByRole('button', { name: 'Remove' })[0])
  await screen.findByText('1 ticked')
  expect(box(1)).not.toBeChecked()
  expect(box(2)).toBeChecked()
})

it('unticks it even when its card is gone by the time the server answers', async () => {
  stubPc()
  const answer = held()
  statusAnswer = answer.response
  renderAt('/', <FeedPage />)
  await tick(1)
  await tick(2)
  fireEvent.click(screen.getAllByRole('button', { name: 'Remove' })[0])
  press('Next')
  await screen.findByText('Job 3')
  press('Clear')  // and what was cleared meanwhile isn't ticked again by the answer
  await tick(3)
  answer.give({})
  await waitFor(() => expect(asked.length).toBeGreaterThan(2))
  press('Previous')
  await screen.findByText('Job 1')
  expect(box(1)).not.toBeChecked()
  screen.getByText('1 ticked')
})

it('ticks on a phone without opening the description, with the bar in reach of the thumb', async () => {
  renderAt('/', <FeedPage />)
  await tick(2)
  expect(box(2)).toBeChecked()
  expect(screen.queryByRole('dialog')).toBeNull()
  screen.getByText('1 ticked')
  screen.getByRole('button', { name: 'Send 1' })
})
