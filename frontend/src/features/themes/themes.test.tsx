import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Theme } from '@/api/types'
import { ThemeEditorPage } from '@/pages/ThemeEditorPage'
import { ThemesPage } from '@/pages/ThemesPage'

const theme = (id: string, name: string, more: Partial<Theme> = {}): Theme => ({
  id, name, description: `${name} look.`, margins: { x: 0.7, y: 0.6 }, first: [], side: [], built_in: true, own: false,
  css: '--accent-ink: #004f90;\n--name-size: 33px;\nfont-family: "Source Sans 3", Arial, sans-serif;\nword-spacing: 0.06em;\n\nh1 { color: var(--accent-ink) }', ...more,
})

let themes: Theme[]
let sent: [string, string, unknown][]
let router: ReturnType<typeof createMemoryRouter>

beforeEach(() => {
  themes = [theme('classic', 'Classic'), theme('modern', 'Modern'), theme('forest', 'Forest', { own: true }), theme('mine', 'Mine', { built_in: false, own: true })]
  sent = []
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })  // jsdom has none
  const settings = { generate_defaults: { theme: 'classic', max_bullets: 5 }, llm_provider: 'claude' }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit = {}) => {
    const reply = (value: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(value), { status })
    const path = url.replace('/api', '')
    const method = init.method ?? 'GET'
    const json = init.body ? JSON.parse(init.body as string) : null
    if (method !== 'GET') sent.push([method, path, json])
    if (path === '/jobs') return reply([])
    if (path === '/settings') {
      if (json) Object.assign(settings, json)
      return reply(settings)
    }
    const id = path.split('/')[2]
    if (method === 'POST') { themes = [...themes, { ...json, id: 'new-one', built_in: false, own: true }]; return reply(themes.at(-1), 201) }
    if (method === 'PUT') { themes = themes.map((t) => (t.id === id ? { ...t, ...json, own: true } : t)); return reply(themes.find((t) => t.id === id)) }
    if (method === 'DELETE') { themes = themes.filter((t) => t.id !== id); return reply(null, 204) }
    return reply(themes)
  }))
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

function open(path: string) {
  router = createMemoryRouter([
    { path: '/themes', element: <ThemesPage /> }, { path: '/themes/:id', element: <ThemeEditorPage /> }, { path: '/', element: <p>Elsewhere</p> },
  ], { initialEntries: [path] })
  return render(<QueryClientProvider client={new QueryClient()}><RouterProvider router={router} /></QueryClientProvider>)
}
const at = () => router.state.location.pathname
const button = (name: string | RegExp) => screen.getByRole('button', { name })
/** The CSS the preview is drawn with. */
const shown = () => document.querySelector('.paper style')!.textContent!

describe('ThemesPage', () => {
  const card = async (name: string) => within((await screen.findByRole('heading', { name })).closest('li')!)

  it('shows every theme, the default one and those you changed', async () => {
    open('/themes')
    expect((await card('Classic')).getByText('Default')).toBeInTheDocument()
    expect((await card('Modern')).queryByText(/Default|Edited|Yours/)).toBeNull()
    expect((await card('Forest')).getByText('Edited')).toBeInTheDocument()
    expect((await card('Mine')).getByText('Yours')).toBeInTheDocument()
    expect(document.querySelectorAll('.paper')).toHaveLength(4)
  })
  it('sets the default and keeps the other defaults', async () => {
    open('/themes')
    fireEvent.click((await card('Modern')).getByRole('button', { name: 'Set as default' }))
    await waitFor(() => expect(sent).toEqual([['PUT', '/settings', { generate_defaults: { theme: 'modern', max_bullets: 5 } }]]))
    await waitFor(async () => expect((await card('Modern')).getByText('Default')).toBeInTheDocument())
  })
  it('makes a new theme from one and opens it', async () => {
    open('/themes')
    fireEvent.click((await card('Modern')).getByRole('button', { name: 'New from this' }))
    await waitFor(() => expect(at()).toBe('/themes/new-one'))
    expect(sent[0]).toEqual(['POST', '/themes', { name: 'Modern copy', description: 'Modern look.', margins: { x: 0.7, y: 0.6 }, first: [], side: [], css: themes[1].css }])
  })
  it('resets a changed built-in, deletes your own, and offers neither for the rest, asking first', async () => {
    open('/themes')
    expect((await card('Modern')).queryByRole('button', { name: /Reset|Delete/ })).toBeNull()
    expect((await card('Forest')).getByRole('button', { name: 'Reset' })).toBeInTheDocument()
    fireEvent.click((await card('Mine')).getByRole('button', { name: 'Delete' }))
    expect(sent).toEqual([])
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete theme' }))
    await waitFor(() => expect(sent).toEqual([['DELETE', '/themes/mine', null]]))
    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Mine' })).toBeNull())
  })
})

describe('ThemeEditorPage', () => {
  const css = () => { fireEvent.mouseDown(screen.getByRole('tab', { name: 'CSS' })); return screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'CSS' }) }

  it('shows a change at once, in the preview and in the CSS, and saves it', async () => {
    open('/themes/modern')
    fireEvent.keyDown(await screen.findByRole('slider', { name: 'Name size' }), { key: 'ArrowRight' })
    fireEvent.change(screen.getByLabelText('Accent'), { target: { value: '#aa0000' } })
    expect(shown()).toContain('--accent-ink: #aa0000;\n--name-size: 34px;')
    expect(css().value).toContain('--accent-ink: #aa0000;\n--name-size: 34px;')
    fireEvent.click(button('Save'))
    await waitFor(() => expect(sent).toEqual([['PUT', '/themes/modern', expect.objectContaining({ css: expect.stringContaining('#aa0000'), name: 'Modern' })]]))
    await waitFor(() => expect(button('Save')).toBeDisabled())  // nothing left to save
  })
  it('sets the spacing a font needs with it', async () => {
    open('/themes/modern')
    fireEvent.change(await screen.findByRole('combobox', { name: 'Font' }), { target: { value: 'Carlito' } })
    expect(shown()).toContain('font-family: Carlito, Calibri')
    expect(shown()).toContain('word-spacing: normal;')
  })
  it('moves sections up and to the side', async () => {
    open('/themes/modern')
    await screen.findByRole('slider', { name: 'Name size' })
    fireEvent.click(button('Move Projects up'))
    fireEvent.click(button('Move Skills to the side column'))
    fireEvent.click(button('Move Contact details to the side column'))
    expect(document.querySelector('.paper-side')).toHaveTextContent(/^SKILLS.*CONTACT/)
    fireEvent.click(button('Save'))
    await waitFor(() => expect(sent[0]?.[2]).toMatchObject({ first: ['PROJECTS'], side: ['SKILLS', 'CONTACT'] }))
    fireEvent.click(button('Move Contact details to the header'))
    fireEvent.click(button('Move Skills to the main column'))
    expect(document.querySelector('.paper-side')).toBeNull()
  })
  it('keeps the last good preview and does not save while a brace is missing', async () => {
    open('/themes/modern')
    await screen.findByRole('slider', { name: 'Name size' })
    fireEvent.change(css(), { target: { value: 'h1 { color: red' } })
    expect(shown()).toContain('--name-size: 33px')
    expect(screen.getByText(/brace/)).toBeInTheDocument()
    expect(button('Save')).toBeDisabled()
    expect(button('Save as new theme')).toBeDisabled()
    fireEvent.change(css(), { target: { value: 'h1 { color: red }' } })
    expect(shown()).toContain('h1 { color: red }')
    expect(button('Save')).toBeEnabled()
  })
  it('saves the changes as a new theme, leaving this one alone, without asking about them', async () => {
    const confirm = vi.spyOn(window, 'confirm')
    open('/themes/modern')
    fireEvent.keyDown(await screen.findByRole('slider', { name: 'Name size' }), { key: 'ArrowRight' })
    fireEvent.click(button('Save as new theme'))
    await waitFor(() => expect(at()).toBe('/themes/new-one'))
    expect(sent).toEqual([['POST', '/themes', expect.objectContaining({ name: 'Modern copy', css: expect.stringContaining('34px') })]])
    expect(await screen.findByDisplayValue('Modern copy')).toBeInTheDocument()
    expect(confirm).not.toHaveBeenCalled()
  })
  it('asks before leaving unsaved changes', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    open('/themes/modern')
    fireEvent.change(await screen.findByLabelText('Theme name'), { target: { value: 'Renamed' } })
    router.navigate('/')
    await waitFor(() => expect(confirm).toHaveBeenCalledOnce())
    expect(at()).toBe('/themes/modern')
    confirm.mockReturnValue(true)
    router.navigate('/')
    await waitFor(() => expect(at()).toBe('/'))
  })
  it('says when the theme is gone', async () => {
    open('/themes/nope')
    expect(await screen.findByText('There is no such theme')).toBeInTheDocument()
  })
})
