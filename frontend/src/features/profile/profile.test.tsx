import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FactList } from '@/features/profile/FactList'
import { NewEntryForm } from '@/features/profile/NewEntryForm'
import type { Obj } from '@/lib/profile'

afterEach(cleanup)
// jsdom has no ResizeObserver; the checkbox measures itself with one.
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} }

describe('FactList', () => {
  it('adds one verified fact per line when you press Enter', () => {
    const onChange = vi.fn()
    render(<FactList entityId="dell" facts={[{ id: 'dell.fact1', text: 'Fixed laptops.', status: 'verified' }]} onChange={onChange} />)
    const box = screen.getByLabelText('Add a fact')
    fireEvent.change(box, { target: { value: 'Replaced disks.\n\nWrote a guide.' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(onChange).toHaveBeenCalledWith([
      { id: 'dell.fact1', text: 'Fixed laptops.', status: 'verified' },
      { id: 'dell.fact2', text: 'Replaced disks.', status: 'verified' },
      { id: 'dell.fact3', text: 'Wrote a guide.', status: 'verified' },
    ])
  })

  it('names a deletion so it can be undone', () => {
    const onChange = vi.fn()
    render(<FactList entityId="dell" facts={[{ id: 'dell.fact1', text: 'Fixed laptops.', status: 'verified' }]} onChange={onChange} />)
    fireEvent.click(screen.getByLabelText('Delete this fact'))
    expect(onChange).toHaveBeenCalledWith([], 'Fact deleted')
  })
})

describe('NewEntryForm', () => {
  it('adds a job only once its title and company are filled in', () => {
    const onAdd = vi.fn()
    const profile: Obj = { work: [], military: [], education: [], certificates: [], projects: [] }
    render(<NewEntryForm section="work" profile={profile} onAdd={onAdd} onCancel={() => {}} />)
    const add = screen.getByRole('button', { name: 'Add job' })
    fireEvent.change(screen.getByLabelText('Title *'), { target: { value: 'QA Engineer' } })
    expect(add).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Company *'), { target: { value: 'Acme' } })
    fireEvent.change(screen.getByLabelText(/Facts, one per line/), { target: { value: 'Built a suite.' } })
    fireEvent.click(add)
    expect(onAdd).toHaveBeenCalledOnce()
    const [next, id] = onAdd.mock.calls[0]
    expect(id).toBe('acme')
    expect((next.work as Obj[])[0]).toMatchObject({ id: 'acme', position: 'QA Engineer', name: 'Acme', startDate: '', endDate: '',
      facts: [{ id: 'acme.fact1', text: 'Built a suite.', status: 'verified' }] })
  })
})
