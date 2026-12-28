import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import type { ApplicationSummary } from '@/api/types'

const stubScreen = (narrow: boolean) => vi.stubGlobal('matchMedia', (media: string) =>
  ({ media, matches: narrow && media.includes('max-width'), addEventListener() {}, removeEventListener() {} }))

/** Makes `usePhone()` false, on a phone's stubs or none. Undo it with `vi.unstubAllGlobals()`. */
export const stubPc = () => { stubScreen(false) }

/** Makes `usePhone()` true and adds what jsdom lacks. Undo it with `vi.unstubAllGlobals()`. */
export function stubPhone() {
  stubScreen(true)
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  vi.stubGlobal('scrollTo', () => {})
  Element.prototype.scrollIntoView = () => {}
  Element.prototype.getAnimations ??= () => []
}

/** Answers the app's requests; what `answer` returns nothing for stays loading. A `Response` goes out as it is. */
export function stubApi(answer: (path: string, json: unknown, method: string) => unknown) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const body = answer(url.replace('/api', ''), init?.body && JSON.parse(init.body as string), init?.method ?? 'GET')
    if (body instanceof Response) return body
    return body === undefined ? new Promise(() => {}) : new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
}

/** Renders inside a router and a query client, as the app does. */
export const renderAt = (path: string, ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></QueryClientProvider>)

/** An application as the list gives it: queued in batch 1, with a resume. */
export const application = (a: Partial<ApplicationSummary> & { id: number }): ApplicationSummary => ({
  job_id: a.id, job_title: `Job ${a.id}`, company: 'Acme', version_id: 1, status: 'queued', mode: 'auto', dry_run: false,
  attended: false, recipe: '', apply_url: '', needs: '', waiting_for: '', error: '', created_at: '', updated_at: '',
  submitted_at: null, heartbeat_at: null, batch: 1, turn: 1, ...a,
})
