import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { FeedQuery } from '@/api/hooks'
import type { FeedResult, FeedSearch } from '@/api/types'
import { renderAt, stubApi, stubPhone } from '@/test-phone'
import { FeedPage } from './FeedPage'

const result = (n: number) => ({
  job: { id: `j${n}`, title: `Job ${n}`, company: 'Acme', location: 'Haifa', description: `What job ${n} is about.`, source: 'greenhouse', url: '', also_at: [], min_years: null },
  score: { percent: 80, tier: 'high', matched: ['Python'], missing: ['Go'], role: '', recommended: false },
  status: '',
}) as unknown as FeedResult
let asked: FeedQuery[] = []

beforeEach(() => {
  stubPhone()
  asked = []
  localStorage.clear()  // the filters are kept across visits
  stubApi((path, json) => {
    if (path !== '/feed/search') return undefined
    const q = json as FeedQuery
    asked.push(q)
    return {
      results: [result(2 * q.page + 1), result(2 * q.page + 2)], page: q.page, n_pages: 2, total: 4, base_total: 4, hidden: 0, pool_size: 9, n_companies: 3,
      counts: {}, years: { stated: 0, unknown: 0 }, facets: q.facets, active: [], fetched_at: '', errors: {}, has_roles: true, can_score: true,
    } as unknown as FeedSearch
  })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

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
