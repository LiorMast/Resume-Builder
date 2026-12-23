import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Diagnosis } from '@/api/types'
import { DiagnosisDetails } from './DiagnosisDetails'

const diagnosis = (more: Partial<Diagnosis> = {}): Diagnosis => ({
  folder: '/home/me/diagnoses/2026-12-23-1532-app38-generic', cause: 'The send button is a div.', sent: 'no',
  permanent_fix: 'Look for [role=button] in Generic.submit.', result: 'submitted', note: '',
  tries: [
    { kind: 'steps', what: 'Click the div', result: 'refused', message: 'submit: no step clicks anything.' },
    { kind: 'code', what: 'A recipe for Oddco', result: 'submitted', message: '' },
  ],
  ...more,
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('DiagnosisDetails', () => {
  it('says why it failed, what was tried and how each try ended', () => {
    render(<DiagnosisDetails diagnosis={diagnosis()} />)
    screen.getByText('The send button is a div.')
    const [first, second] = screen.getAllByRole('listitem').map((li) => li.textContent)
    expect(first).toContain('Repair steps')
    expect(first).toContain('Refused')
    expect(first).toContain('no step clicks anything')
    expect(second).toContain('Rewritten code')
    expect(second).toContain('Sent')
    screen.getByText('Look for [role=button] in Generic.submit.')
  })
  it('says when a fix waits for Retry', () => {
    render(<DiagnosisDetails diagnosis={diagnosis({ tries: [{ kind: 'steps', what: 'Click the div', result: 'ready', message: '' }] })} />)
    expect(screen.getByRole('listitem').textContent).toContain('For Retry')
  })
  it('copies the folder of the report', () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    render(<DiagnosisDetails diagnosis={diagnosis()} />)
    fireEvent.click(screen.getByRole('button', { name: /copy/i }))
    expect(writeText).toHaveBeenCalledWith('/home/me/diagnoses/2026-12-23-1532-app38-generic')
  })
  it('leaves out what there is none of, and shows the note when Claude had no answer', () => {
    render(<DiagnosisDetails diagnosis={diagnosis({ cause: '', permanent_fix: '', tries: [], note: 'Claude could not diagnose it: signed out' })} />)
    screen.getByText('Claude could not diagnose it: signed out')
    expect(screen.queryByRole('list')).toBeNull()
    expect(screen.queryByText('Suggested permanent fix')).toBeNull()
  })
})
