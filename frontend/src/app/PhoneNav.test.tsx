import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { renderAt, stubApi, stubPhone } from '@/test-phone'
import { PhoneNav } from './PhoneNav'

beforeEach(() => { stubPhone(); stubApi(() => undefined) })
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const Path = () => <output>{useLocation().pathname}</output>

it('has the main pages, marks the open one and counts what waits for you', () => {
  renderAt('/jobs', <PhoneNav needs={4} />)
  const bar = within(screen.getByRole('navigation', { name: 'Main' }))
  expect(bar.getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/', '/jobs', '/add', '/applications'])
  expect(bar.getByRole('link', { current: 'page' })).toHaveTextContent('Jobs')
  bar.getByLabelText('4 waiting for you')
})

it('goes to the other pages from the More drawer, which then closes', async () => {
  renderAt('/', <><PhoneNav /><Path /></>)
  fireEvent.click(screen.getByRole('button', { name: 'More' }))
  const more = within(await screen.findByRole('dialog', { name: 'More' }))
  expect(more.getAllByRole('link').map((a) => a.textContent)).toEqual(['Profile', 'Resumes', 'Themes', 'Job search setup', 'Parts', 'Keywords', 'Settings'])
  fireEvent.click(more.getByRole('link', { name: 'Settings' }))
  expect(document.querySelector('output')).toHaveTextContent('/settings')
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'More' })).toBeNull())
})
