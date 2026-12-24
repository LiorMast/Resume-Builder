import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { SliderField } from './SliderField'

beforeEach(() => { vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }) })  // jsdom has none
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('names its thumb, shows its value and reports the one chosen', () => {
  const onChange = vi.fn()
  render(<SliderField label="Tries" value={3} max={10} onChange={onChange} />)
  const thumb = screen.getByRole('slider', { name: 'Tries' })
  expect([thumb.getAttribute('aria-valuenow'), thumb.getAttribute('aria-valuemax')]).toEqual(['3', '10'])
  screen.getByText('3')
  fireEvent.keyDown(thumb, { key: 'ArrowRight' })
  expect(onChange).toHaveBeenCalledExactlyOnceWith(4)
})

it('takes steps between two numbers, shows the unit, and can report every step on the way', () => {
  const onChange = vi.fn()
  render(<SliderField label="Text size" value={12.5} min={11} max={17} step={0.5} unit="px" live onChange={onChange} />)
  const thumb = screen.getByRole('slider', { name: 'Text size' })
  expect(thumb).toHaveAttribute('aria-valuemin', '11')
  screen.getByText('12.5px')
  fireEvent.keyDown(thumb, { key: 'ArrowRight' })
  expect(onChange).toHaveBeenCalledExactlyOnceWith(13)
})
