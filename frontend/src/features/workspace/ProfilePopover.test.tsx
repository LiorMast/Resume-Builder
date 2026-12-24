import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobView, ProfileEntry, ProfileFact } from '@/api/types'
import { ProfilePopover } from './ProfilePopover'

const fact = (id: string, text: string, more: Partial<ProfileFact> = {}): ProfileFact =>
  ({ id, text, status: 'verified', matched: [], in_resume: false, covered: false, ...more })

const ENTRIES: ProfileEntry[] = [
  { entity: 'dell', kind: 'work', title: 'Support — Dell', dates: '2019–2020', in_resume: true, facts: [
    fact('dell.linux', 'Patched Linux servers.', { matched: ['Linux'], in_resume: true }),
    fact('dell.docs', 'Documented known issues.', { covered: true }),
    fact('dell.sap', 'Worked with SAP.', { status: 'unconfirmed' })] },
  { entity: 'birch', kind: 'projects', title: 'Birch', dates: '', in_resume: false, facts: [
    fact('birch.fact1', 'Surveyed forty hikers.'), fact('birch.fact2', 'Designed printed posters.')] },
  { entity: 'cedar', kind: 'projects', title: 'Cedar', dates: '', in_resume: false, facts: [fact('cedar.fact1', 'Packed services.')] },
  { entity: 'orchid', kind: 'projects', title: 'Orchid', dates: '', in_resume: true, facts: [
    fact('orchid.fact1', 'Wrote a crawler.', { in_resume: true }), fact('orchid.fact2', 'Parsed PDFs.'),
    fact('orchid.fact3', 'Cut run time by half.'), fact('orchid.fact4', 'Won a prize.', { status: 'unconfirmed' }),
    fact('orchid.fact5', 'Presented it.', { covered: true })] },
]
const view = { job: { id: 7, updated_at: 'now' } } as JobView

const fetchMock = vi.fn()
const posts = () => fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST').map(([url, init]) => [url, JSON.parse(init.body)])

beforeEach(() => {
  // cmdk uses both; jsdom has neither.
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  Element.prototype.scrollIntoView = () => {}
  fetchMock.mockReset()
  fetchMock.mockImplementation(async (_url: string, init?: RequestInit) =>
    new Response(JSON.stringify(init?.method === 'POST' ? view : ENTRIES), { status: 200, headers: { 'Content-Type': 'application/json' } }))
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

async function open(props: { entity?: string; onLibrary?: () => void } = {}) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ProfilePopover view={view} trigger={<button>Open</button>} {...props} />
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByText('Open'))
  await screen.findByText('Documented known issues.')
}
const row = (text: string) => screen.getByText(text).closest('[cmdk-item]')!

describe('ProfilePopover', () => {
  it('lists the whole profile and says what the resume already has', async () => {
    await open()
    expect(screen.getByText('Support — Dell · 2019–2020')).toBeInTheDocument()
    expect(row('Patched Linux servers.')).toHaveAttribute('aria-disabled', 'true')
    expect(row('Patched Linux servers.')).toHaveTextContent('On the resume')
    expect(row('Documented known issues.')).toHaveTextContent('Another bullet says this')
    expect(row('Documented known issues.')).not.toHaveTextContent('verified')
    expect(row('Worked with SAP.')).toHaveTextContent('unconfirmed')
  })
  it('shows only one entry’s facts under that entry, with a way to the library', async () => {
    const onLibrary = vi.fn()
    await open({ entity: 'dell', onLibrary })
    expect(screen.queryByText('Surveyed forty hikers.')).toBeNull()
    fireEvent.click(screen.getByText(/More sentences in the Library/))
    expect(onLibrary).toHaveBeenCalled()
    expect(screen.queryByText('Documented known issues.')).toBeNull()
  })
  it('finds facts by the words typed, in any order', async () => {
    await open()
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'issues docum' } })
    expect(screen.getByText('Documented known issues.')).toBeInTheDocument()
    expect(screen.queryByText('Worked with SAP.')).toBeNull()
  })
  it('adds a fact and stays open', async () => {
    await open()
    fireEvent.click(row('Documented known issues.'))
    await waitFor(() => expect(posts()).toEqual([['/api/jobs/7/bullets', { fact_id: 'dell.docs' }]]))
    expect(screen.getByText('Documented known issues.')).toBeInTheDocument()
  })
  const group = (title: string) => within(screen.getByText(title).closest('[cmdk-group]')! as HTMLElement)
  it('adds a whole entry that was left out', async () => {
    await open()
    fireEvent.click(group('Birch').getByText('Add this project with its best facts'))
    await waitFor(() => expect(posts()).toEqual([['/api/jobs/7/entries', { entity: 'birch' }]]))
    expect(screen.queryByText('Add this job with its best facts')).toBeNull()
  })
  it('adds a left-out entry with all its facts, when it has more than one', async () => {
    await open()
    fireEvent.click(group('Birch').getByText('Add this project with all its facts'))
    await waitFor(() => expect(posts()).toEqual([['/api/jobs/7/entries', { entity: 'birch', all_facts: true }]]))
    expect(group('Cedar').queryByText(/all its facts/)).toBeNull()
  })
  it('adds the facts an entry on the resume still lacks, counting only those that would be added', async () => {
    await open()
    fireEvent.click(group('Orchid').getByText('Add its other 2 facts'))
    await waitFor(() => expect(posts()).toEqual([['/api/jobs/7/entries', { entity: 'orchid', all_facts: true }]]))
    expect(group('Support — Dell · 2019–2020').queryByText(/Add its other/)).toBeNull()
  })
})
