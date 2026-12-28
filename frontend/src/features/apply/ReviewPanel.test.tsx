import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Application } from '@/api/types'
import { ReviewPanel } from './ReviewPanel'

let app: Partial<Application>
const posts: { url: string; json: object }[] = []

beforeEach(() => {
  app = {
    id: 38, job_id: 1, version_id: 2, status: 'submitted', recipe: 'generic', job_title: 'Backend Dev', company: 'Acme',
    needs: '', error: '', waiting_for: '', dry_run: false, questions: [], answers: [], events: [], diagnosis: null, diagnosing: false,
  }
  posts.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith('/recipes')) return new Promise(() => {})
    if (init?.method === 'POST') {
      const json = JSON.parse(init.body as string)
      posts.push({ url, json })
      app = { ...app, status: 'failed', error: `You marked it as failed: ${json.details}`, diagnosing: true }
    }
    return new Response(JSON.stringify(app), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const show = () => render(<QueryClientProvider client={new QueryClient()}><ReviewPanel id={38} onClose={() => {}} /></QueryClientProvider>)

it('marks a sent application as failed with what went wrong, and says that Claude looks into it', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'It failed…' }))
  const dialog = within(await screen.findByRole('dialog', { name: 'Mark it as failed?' }))
  const confirm = dialog.getByRole('button', { name: 'Mark as failed' }) as HTMLButtonElement
  const details = dialog.getByRole('textbox', { name: 'What went wrong?' })
  expect(confirm.disabled).toBe(true)
  fireEvent.change(details, { target: { value: '   ' } })
  expect(confirm.disabled).toBe(true)
  fireEvent.change(details, { target: { value: ' No email came. ' } })
  fireEvent.click(confirm)
  await screen.findByText('You marked it as failed: No email came.')
  expect(posts).toEqual([{ url: '/api/applications/38/mark-failed', json: { details: 'No email came.' } }])
  await screen.findByText(/Claude is looking into/)
  expect((screen.getByRole('button', { name: 'Retry' }) as HTMLButtonElement).disabled).toBe(true)  // its fix isn't there yet
})

it('offers it when sending is unsure, and not for an application that already failed', async () => {
  app = { ...app, status: 'unsure' }
  show()
  await screen.findByRole('button', { name: 'It failed…' })
  cleanup()
  app = { ...app, status: 'failed' }
  show()
  await waitFor(() => expect((screen.getByRole('button', { name: 'Retry' }) as HTMLButtonElement).disabled).toBe(false))
  expect(screen.queryByRole('button', { name: 'It failed…' })).toBeNull()
})

it('tells a batch job whose resume is still to be built from one whose saved version was deleted', async () => {
  app = { ...app, status: 'queued', version_id: null, batch: 1 }
  show()
  await screen.findByText('No resume has been built for it yet.')
  cleanup()
  const built = { id: 5, at: '2026-12-28T10:00:00+00:00', kind: 'resume', message: 'Built the resume.', has_shot: false }
  for (const deleted of [{ batch: 1, events: [built] }, { batch: null }]) {
    app = { ...app, status: 'submitted', events: [], ...deleted }
    show()
    await screen.findByText('The saved version was deleted.')
    cleanup()
  }
})
