import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ProviderSelect } from './ProviderSelect'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const show = (settings: Promise<Response>) => {
  vi.stubGlobal('fetch', vi.fn(() => settings))
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ProviderSelect value="" onChange={() => {}} />
    </QueryClientProvider>,
  )
  return screen.getByLabelText('AI provider') as HTMLSelectElement
}

describe('ProviderSelect', () => {
  it('shows Claude until the settings are in', () => {
    expect(show(new Promise(() => {})).value).toBe('claude')
  })

  it('shows the provider chosen in Settings', async () => {
    const select = show(Promise.resolve(new Response(JSON.stringify({ llm_provider: 'groq' }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    await waitFor(() => expect(select.value).toBe('groq'))
  })
})
