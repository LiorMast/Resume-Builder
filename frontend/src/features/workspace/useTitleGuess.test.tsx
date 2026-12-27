import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, renderHook, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { keys } from '@/api/hooks'
import type { JobView } from '@/api/types'
import { useTitleGuess } from './useTitleGuess'

const view = (guess_title: boolean, title = 'Join us!', id = 7) => ({ job: { id, title }, guess_title }) as JobView
const NAMED = view(false)
const fetchMock = vi.fn()
let status: number

beforeEach(() => {
  status = 200
  fetchMock.mockReset()
  fetchMock.mockImplementation(async () =>
    new Response(JSON.stringify(status === 200 ? NAMED : { error: 'The AI call failed' }), { status, headers: { 'Content-Type': 'application/json' } }))
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

function guess(first: JobView) {
  const qc = new QueryClient()
  const hook = renderHook((v: JobView) => useTitleGuess(v), {
    initialProps: first,
    wrapper: ({ children }) => <StrictMode><QueryClientProvider client={qc}>{children}</QueryClientProvider></StrictMode>,
  })
  return { qc, ...hook }
}

it('asks once for an unclear title and shows the answer', async () => {
  const { qc, rerender } = guess(view(true))
  await waitFor(() => expect(qc.getQueryData(keys.job(7))).toEqual(NAMED))
  rerender(view(true))
  expect(fetchMock.mock.calls.map(([url, init]) => [url, init.method])).toEqual([['/api/jobs/7/title', 'POST']])
})

it('asks nothing about a clear title', () => {
  guess(view(false))
  expect(fetchMock).not.toHaveBeenCalled()
})

it('does not repeat a failed call, but asks again about a new title', async () => {
  status = 502
  const { qc, rerender } = guess(view(true))
  await waitFor(() => expect(fetchMock).toHaveBeenCalled())
  await waitFor(() => expect(qc.isMutating()).toBe(0))
  rerender({ ...view(true) })
  expect(fetchMock).toHaveBeenCalledTimes(1)
  rerender(view(true, 'Come work with us'))
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
})
