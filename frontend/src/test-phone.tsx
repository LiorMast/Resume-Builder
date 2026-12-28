import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'

/** Makes `usePhone()` true and adds what jsdom lacks. Undo it with `vi.unstubAllGlobals()`. */
export function stubPhone() {
  vi.stubGlobal('matchMedia', (media: string) => ({ media, matches: media.includes('max-width'), addEventListener() {}, removeEventListener() {} }))
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  vi.stubGlobal('scrollTo', () => {})
  Element.prototype.scrollIntoView = () => {}
  Element.prototype.getAnimations ??= () => []
}

/** Answers the app's requests; what `answer` returns nothing for stays loading. */
export function stubApi(answer: (path: string, json: unknown, method: string) => unknown) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const body = answer(url.replace('/api', ''), init?.body && JSON.parse(init.body as string), init?.method ?? 'GET')
    return body === undefined ? new Promise(() => {}) : new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
}

/** Renders inside a router and a query client, as the app does. */
export const renderAt = (path: string, ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></QueryClientProvider>)
