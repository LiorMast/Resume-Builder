import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { ApplySettings } from '@/api/types'
import { SettingsPage } from './SettingsPage'

let saved: ApplySettings
const puts: object[] = []

beforeEach(() => {
  saved = { mode: 'auto', show_browser: true, fix_tries: 3, code_tries: 1 }
  puts.length = 0
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })  // jsdom has none
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (!url.endsWith('/apply/settings')) return new Promise(() => {})  // the page's other sections stay loading
    if (init?.method === 'PUT') {
      const patch = JSON.parse(init.body as string)
      puts.push(patch)
      saved = { ...saved, ...patch }
      saved.code_tries = Math.min(saved.code_tries, saved.fix_tries)  // as the server does
    }
    return new Response(JSON.stringify(saved), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const show = () => render(<QueryClientProvider client={new QueryClient()}><SettingsPage /></QueryClientProvider>)
const tries = () => screen.findByRole('slider', { name: 'Tries to fix a failed application' })

it('sets how often a failed application is tried again, and how many of those rewrite the recipe', async () => {
  show()
  await tries()
  screen.getByText('2 tries with repair steps, then 1 with rewritten code.')
  fireEvent.keyDown(screen.getByRole('slider', { name: 'Of those, with rewritten code' }), { key: 'ArrowRight' })
  await screen.findByText('1 try with repair steps, then 2 with rewritten code.')
  fireEvent.keyDown(await tries(), { key: 'Home' })
  await screen.findByText('A failed application is diagnosed, but not tried again.')
  await waitFor(() => expect(puts).toEqual([{ code_tries: 2 }, { fix_tries: 0 }]))
  expect(screen.queryByRole('slider', { name: 'Of those, with rewritten code' })).toBeNull()
})
