import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { stubPhone } from '@/test-phone'
import { DataTable } from './DataTable'
import { DetailDrawer } from './DetailDrawer'
import { Flyout } from './Flyout'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const drawer = () => document.querySelector('[data-slot=drawer]')
const flyout = <Flyout title="Options" trigger={<button type="button">Open</button>}><p>inside</p></Flyout>

it('opens a flyout as a popover on the PC and as a titled drawer on a phone', async () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  render(flyout)
  fireEvent.click(screen.getByRole('button', { name: 'Open' }))
  await screen.findByText('inside')
  expect(drawer()).toBeNull()
  cleanup()

  stubPhone()
  render(flyout)
  fireEvent.click(screen.getByRole('button', { name: 'Open' }))
  within(await screen.findByRole('dialog', { name: 'Options' })).getByText('inside')
  expect(drawer()).not.toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Close' }))
  await waitFor(() => expect(drawer()).toBeNull())
})

it('shows a row’s details in a drawer with its buttons below them', async () => {
  stubPhone()
  const onClose = vi.fn()
  render(<DetailDrawer open onClose={onClose} title="Acme" footer={<button type="button">Approve</button>}>answers</DetailDrawer>)
  const shown = within(await screen.findByRole('dialog', { name: 'Acme' }))
  shown.getByText('answers')
  expect(shown.getByRole('button', { name: 'Approve' }).closest('footer')).not.toBeNull()
  fireEvent.click(shown.getByRole('button', { name: 'Close' }))
  expect(onClose).toHaveBeenCalledOnce()
})

it('lists a table’s rows as cards that open on a tap', () => {
  stubPhone()
  const onRowClick = vi.fn()
  const rows = [{ id: 1, name: 'Acme', city: 'Haifa' }, { id: 2, name: 'Globex', city: '' }]
  render(<DataTable rows={rows} rowKey={(r) => r.id} onRowClick={onRowClick}
    columns={[{ header: 'Company', cell: (r) => r.name }, { header: 'City', cell: (r) => r.city }]} />)
  expect(screen.queryByRole('table')).toBeNull()
  const [acme, globex] = screen.getAllByRole('listitem')
  expect(acme).toHaveTextContent('AcmeCityHaifa')
  expect(globex).toHaveTextContent(/^Globex$/)  // no label without a value
  fireEvent.click(acme)
  expect(onRowClick).toHaveBeenCalledWith(rows[0])
})
