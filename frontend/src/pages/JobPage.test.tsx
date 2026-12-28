import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Bullet, JobView, SlotDetail, Theme } from '@/api/types'
import { renderAt, stubApi, stubPhone } from '@/test-phone'
import { JobPage } from './JobPage'

const bullet = (slot: string, text: string): Bullet => ({ slot, source: 'p1', label: '', text, status: 'verified', matched: [] })
const summary = { ...bullet('summary', 'Builds services.'), entity: '' }
const bullets = [bullet('acme|1', 'Built an API.'), bullet('acme|2', 'Wrote the tests.')]
const theme = { id: 'classic', name: 'Classic', description: '', margins: { x: 0.5, y: 0.5 }, first: [], side: [], css: '', built_in: true, own: false } as Theme

let view: JobView
const removed: string[] = []

beforeEach(() => {
  stubPhone()
  removed.length = 0
  view = {
    job: { id: 1, title: 'Backend Engineer', company: 'Acme', location: '', apply_url: '', posting: 'Go', notes: '', contacts: [], links: [], edits: {}, added: [], removed: [], shorts: {}, application: null, updated_at: '1' },
    resume: {
      name: 'Dana Levi', contact: [], title: 'Backend Engineer', summary, wanted: ['Python', 'Go'], matched: ['Python'], gaps: ['Go'], theme: 'classic',
      sections: [{ heading: 'EXPERIENCE', entries: [{ title: 'Acme', dates: '2024', lines: [], entity: 'acme', bullets }] }],
    },
    options: { page_goal: 1, shorten_over: 2, theme: 'classic', allow: [] },
    stale_edits: [], hidden: [], keywords: [], shorts: [], posting_title: 'Backend Engineer', title_options: [], guess_title: false,
  } as unknown as JobView
  stubApi((path) => {
    if (path === '/jobs/1') return view
    if (path === '/themes') return [theme]
    const [, slot, action] = path.match(/^\/jobs\/1\/slots\/([^/?]+)(\/remove)?/) ?? []
    if (!slot) return undefined
    const name = decodeURIComponent(slot)
    if (action) {
      removed.push(name)
      const [section] = view.resume.sections
      const left = section.entries[0].bullets.filter((b) => b.slot !== name)
      view = { ...view, resume: { ...view.resume, sections: [{ ...section, entries: [{ ...section.entries[0], bullets: left }] }] } }
      return view
    }
    return {
      slot: { slot: name, kind: 'bullet', entity: 'acme', heading: 'EXPERIENCE', entry: 'Acme' },
      item: bullets.find((b) => b.slot === name), edited: false, target: null, same: [], other: [],
    } as SlotDetail
  })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const sentence = (text: string) => screen.findByRole('button', { name: text })
const show = () => renderAt('/jobs/1', <main><Routes><Route path="/jobs/:id" element={<JobPage />} /></Routes></main>)
/** The editor's drawer once it holds this text, and its field for typing. */
const editor = async (text: string) => {
  const drawer = within(await screen.findByRole('dialog', { name: 'Acme' }))
  const field = () => drawer.getByLabelText('Text', { selector: 'textarea' })
  await waitFor(() => expect(field()).toHaveValue(text))
  return { ...drawer, type: (value: string) => fireEvent.change(field(), { target: { value } }) }
}

it('has the resume first, with the keywords and the tools in drawers', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Keywords and length' }))
  const keywords = within(await screen.findByRole('dialog', { name: 'Keywords and length' }))
  keywords.getByText('Go')
  fireEvent.click(keywords.getByRole('button', { name: 'Close' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  fireEvent.click(screen.getByRole('button', { name: 'Tools' }))
  const tools = within(await screen.findByRole('dialog', { name: 'Tools' }))
  for (const name of ['Theme', 'Options', 'Add from profile', 'Shorten', 'Library', 'Similar']) tools.getByRole('button', { name })
})

it('edits a tapped sentence in a drawer, and the resume shows it as it is typed', async () => {
  show()
  fireEvent.click(await sentence('Built an API.'))
  const drawer = await editor('Built an API.')
  drawer.type('Built two APIs.')
  await sentence('Built two APIs.')
})

it('asks before a change that was not applied is dropped', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
  show()
  fireEvent.click(await sentence('Built an API.'))
  const drawer = await editor('Built an API.')
  drawer.type('Built two APIs.')
  await sentence('Built two APIs.')

  fireEvent.click(drawer.getByRole('button', { name: 'Close' }))
  fireEvent.click(await sentence('Wrote the tests.'))
  expect(confirm).toHaveBeenCalledTimes(2)
  await editor('Built two APIs.')

  confirm.mockReturnValue(true)
  fireEvent.click(await sentence('Wrote the tests.'))
  const next = await editor('Wrote the tests.')
  await sentence('Built an API.')
  fireEvent.click(next.getByRole('button', { name: 'Close' }))  // nothing changed here, so nothing to ask
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(confirm).toHaveBeenCalledTimes(3)
})

it('takes a sentence off the resume from its editor', async () => {
  show()
  fireEvent.click(await sentence('Built an API.'))
  fireEvent.click((await editor('Built an API.')).getByRole('button', { name: 'Remove' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(removed).toEqual(['acme|1'])
  expect(screen.queryByRole('button', { name: 'Built an API.' })).toBeNull()
  await sentence('Wrote the tests.')
})
