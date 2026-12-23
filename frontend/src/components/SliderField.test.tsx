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
