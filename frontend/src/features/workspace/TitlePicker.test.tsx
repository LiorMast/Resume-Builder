import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { TitlePicker } from './TitlePicker'

const onPick = vi.fn()

beforeEach(() => {
  onPick.mockReset()
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })  // jsdom has none
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const open = (props: { title?: string; posting?: string; options?: string[] } = {}) => {
  render(
    <TitlePicker title="Backend Engineer" posting="Backend Engineer" options={['Backend Developer', 'Backend Engineer', 'Server Side Developer']}
      onPick={onPick} {...props}><b>shown</b></TitlePicker>,
  )
  fireEvent.click(screen.getByTitle('Change the title'))
}
const options = () => screen.getAllByRole('option').map((o) => o.textContent)

it('offers the posting’s title first, then the similar ones, each once', () => {
  open()
  expect(options()).toEqual(['Backend Engineerfrom the posting', 'Backend Developer', 'Server Side Developer'])
  expect(screen.getByRole('option', { selected: true })).toHaveTextContent('Backend Engineer')
})

it('offers only the similar ones when the posting’s title is unclear', () => {
  open({ posting: '', title: 'QA Engineer', options: ['QA Engineer', 'QA Tester'] })
  expect(options()).toEqual(['QA Engineer', 'QA Tester'])
})

it('picks one and closes', () => {
  open()
  fireEvent.click(screen.getByText('Server Side Developer'))
  expect(onPick.mock.calls).toEqual([['Server Side Developer']])
  expect(screen.queryByRole('option')).toBeNull()
})

it('takes a title typed by hand; an empty one goes back to the posting’s', () => {
  open()
  const type = (value: string) => {
    fireEvent.change(screen.getByLabelText('Resume title'), { target: { value } })
    fireEvent.submit(screen.getByLabelText('Resume title'))
  }
  type('  API Developer ')
  fireEvent.click(screen.getByTitle('Change the title'))
  type('')
  expect(onPick.mock.calls).toEqual([['API Developer'], ['']])
})

it('saves nothing when the title stays as it was', () => {
  open()
  fireEvent.submit(screen.getByLabelText('Resume title'))
  expect(onPick).not.toHaveBeenCalled()
})
