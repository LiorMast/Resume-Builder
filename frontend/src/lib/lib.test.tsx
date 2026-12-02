import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Resume } from '@/api/types'
import { Marked } from '@/components/Marked'
import { ResumePaper } from '@/components/ResumePaper'
import { keywordPattern } from './keywords'
import { blankLike, isTable, problemSections } from './profile'

describe('keywordPattern', () => {
  it('matches aliases as whole words, like the Python tagger', () => {
    const rx = keywordPattern('C#', 'C#; C-Sharp')
    expect('Built it in C# and c-sharp'.match(rx)).toEqual(['C#', 'c-sharp'])
    expect('C#m'.match(keywordPattern('C#'))).toBeNull()
    expect('JavaScript'.match(keywordPattern('Java'))).toBeNull()
  })
  it('allows a Hebrew prefix letter', () => {
    expect('ניסיון בפייתון'.match(keywordPattern('Python', 'פייתון'))?.[0]).toBe('בפייתון')
  })
})

describe('Marked', () => {
  it('wraps every match in a highlighter mark', () => {
    const { container } = render(<p><Marked text="Python and more python" pattern={keywordPattern('Python')} /></p>)
    expect([...container.querySelectorAll('mark.kw')].map((m) => m.textContent)).toEqual(['Python', 'python'])
    expect(container.textContent).toBe('Python and more python')
  })
})

describe('ResumePaper', () => {
  const resume: Resume = {
    name: 'Test Person', contact: ['t@example.com'], title: 'Engineer',
    summary: { slot: 'summary', source: 'x', label: '', text: 'Builds things.', status: 'verified', matched: [], entity: '' },
    sections: [{ heading: 'PROFESSIONAL EXPERIENCE', entries: [{ title: 'Dev — Acme', dates: '2020–2021', lines: [], entity: 'acme',
      bullets: [{ slot: 'acme|part:1', source: 'part:1', label: 'Ops', text: 'Ran servers.', status: 'unreviewed', matched: [] }] }] }],
    wanted: [], matched: [], gaps: [],
  }
  it('shows the resume with its status tags and lets the page add tools around items', () => {
    render(<ResumePaper resume={resume} renderItem={(item, content) => <span data-testid={item.slot}>{content}</span>} />)
    expect(screen.getByText('Test Person')).toBeInTheDocument()
    expect(screen.getByTestId('acme|part:1')).toHaveTextContent('Ops: Ran servers.unreviewed')
    expect(screen.getByTestId('summary')).toHaveTextContent('Builds things.')
  })
})

describe('profile helpers', () => {
  it('builds blank entries and recognises tables', () => {
    expect(blankLike({ a: 'x', n: 3, b: true, l: ['y'], o: { z: null } })).toEqual({ a: '', n: 0, b: false, l: [], o: { z: null } })
    expect(isTable([{ name: 'Linux', evidence: ['a'] }])).toBe(true)
    expect(isTable([{ name: 'x', facts: [{ id: 1 }] }])).toBe(false)
  })
  it('finds which sections a validation problem is about', () => {
    const profile = { basics: { name: '' }, work: [{ id: 'dell' }], skillInventory: [] }
    expect(problemSections(["basics.name is empty.", "Fact 'dell.x' has no text.", "Skill 'Go' tier must be one of a"], profile))
      .toEqual(new Set(['basics', 'work', 'skillInventory']))
  })
})
