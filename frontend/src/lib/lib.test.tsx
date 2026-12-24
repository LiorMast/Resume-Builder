import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Resume, Theme } from '@/api/types'
import { Marked } from '@/components/Marked'
import { PillPanel } from '@/components/PillPanel'
import { ResumePaper } from '@/components/ResumePaper'
import { ThemePicker } from '@/features/workspace/ThemePicker'
import { activeChips, ago, clearedFacets, DEFAULT_FACETS, dropChip, facetOptions, fromLines } from './feed'
import { keywordPattern } from './keywords'
import { blankLike, isTable, type Json, problemSections, syncSkills } from './profile'
import { arrange } from './paperLayout'
import { themeOf, withPreview } from './resume'

describe('keywordPattern', () => {
  it('matches aliases as whole words, like the Python tagger', () => {
    const rx = keywordPattern('C#', 'C#; C-Sharp')
    expect('Built it in C# and c-sharp'.match(rx)).toEqual(['C#', 'c-sharp'])
    expect('C#m'.match(keywordPattern('C#'))).toBeNull()
    expect('JavaScript'.match(keywordPattern('Java'))).toBeNull()
  })
  it('allows a Hebrew prefix letter', () => {
    expect('ניסיון בפייתון'.match(keywordPattern('Python', 'פייתון'))?.[0]).toBe('בפייתון')
    expect('ובבדיקות'.match(keywordPattern('Software Testing', 'בדיקות'))?.[0]).toBe('ובבדיקות')
  })
})

describe('Marked', () => {
  it('wraps every match in a highlighter mark', () => {
    const { container } = render(<p><Marked text="Python and more python" pattern={keywordPattern('Python')} /></p>)
    expect([...container.querySelectorAll('mark.kw')].map((m) => m.textContent)).toEqual(['Python', 'python'])
    expect(container.textContent).toBe('Python and more python')
  })
})

const theme = (more: Partial<Theme> = {}): Theme =>
  ({ id: 'plain', name: 'Plain', description: '', margins: { x: 0.7, y: 0.6 }, first: [], side: [], css: 'h1 { color: red }', built_in: true, own: false, ...more })

describe('ResumePaper', () => {
  const resume: Resume = {
    name: 'Test Person', contact: ['t@example.com'], title: 'Engineer',
    summary: { slot: 'summary', source: 'x', label: '', text: 'Builds things.', status: 'verified', matched: [], entity: '' },
    sections: [{ heading: 'PROFESSIONAL EXPERIENCE', entries: [{ title: 'Dev — Acme', dates: '2020–2021', lines: [], entity: 'acme',
      bullets: [{ slot: 'acme|part:1', source: 'part:1', label: 'Ops', text: 'Ran servers.', status: 'unreviewed', matched: [] }] }] }],
    wanted: [], matched: [], gaps: [],
  }
  it('shows the resume with its status tags and lets the page add tools around items', () => {
    render(<ResumePaper resume={resume} theme={theme()} renderItem={(item, content) => <span data-testid={item.slot}>{content}</span>} />)
    expect(screen.getByText('Test Person')).toBeInTheDocument()
    expect(screen.getByTestId('acme|part:1')).toHaveTextContent('Ops: Ran servers.unreviewed')
    expect(screen.getByTestId('summary')).toHaveTextContent('Builds things.')
  })
  it('lets the page wrap entry titles and skill categories, and prints without status tags', () => {
    const withSkills: Resume = { ...resume, sections: [...resume.sections, { heading: 'SKILLS', entries: [{ title: '', dates: '', lines: ['Cloud: AWS'], bullets: [] }] }] }
    const { container } = render(<ResumePaper resume={withSkills} theme={theme()} print
      renderEntryTitle={(entity, content) => <div data-testid={`entry-${entity}`}>{content}</div>}
      renderSkill={(label, content) => <div data-testid={`skill-${label}`}>{content}</div>} />)
    expect(screen.getByTestId('entry-acme')).toHaveTextContent('Dev — Acme2020–2021')
    expect(screen.getByTestId('skill-Cloud')).toHaveTextContent('Cloud: AWS')
    expect(container).not.toHaveTextContent('unreviewed')
  })
  it('shows previewed text in place of the saved text', () => {
    const shown = withPreview(resume, [{ slot: 'acme|part:1', label: '', text: 'Kept servers up.' }, { slot: 'summary', label: '', text: 'Ships.' }])
    expect(shown.summary.text).toBe('Ships.')
    expect(shown.sections[0].entries[0].bullets[0]).toMatchObject({ label: '', text: 'Kept servers up.', status: 'unreviewed' })
    expect(resume.summary.text).toBe('Builds things.')  // the saved resume is untouched
  })
})

describe('themes', () => {
  const section = (heading: string) => ({ heading, entries: [{ title: '', dates: '', lines: [`${heading} text`], bullets: [] }] })
  const sections = ['WORK', 'PROJECTS', 'EDUCATION', 'SKILLS'].map(section)
  const headings = (list: { heading: string }[]) => list.map((s) => s.heading)
  const resume = { name: 'Test Person', contact: ['t@example.com', 'Town'], title: 'Engineer', summary: { text: '' }, sections } as unknown as Resume

  it('moves `first` sections up and `side` ones aside, and keeps the rest in place', () => {
    expect(headings(arrange(sections, theme()).main)).toEqual(['WORK', 'PROJECTS', 'EDUCATION', 'SKILLS'])
    const { main, side } = arrange(sections, theme({ first: ['EDUCATION'], side: ['CONTACT', 'SKILLS', 'NOT THERE'] }))
    expect(headings(main)).toEqual(['EDUCATION', 'WORK', 'PROJECTS'])
    expect(headings(side)).toEqual(['SKILLS'])
  })
  it('draws the side column, with the contact details when they are asked for there', () => {
    const { container } = render(<ResumePaper resume={resume} theme={theme({ side: ['CONTACT', 'SKILLS'] })} />)
    expect(container.querySelector('.paper-header')).not.toHaveTextContent('t@example.com')
    expect(container.querySelector('.paper-side')).toHaveTextContent('CONTACTt@example.comTownSKILLSSKILLS text')
    expect(container.querySelector('.paper-main')).not.toHaveTextContent('SKILLS')
    expect(container.querySelector('style')?.textContent).toContain('.paper[data-theme="plain"] {\nh1 { color: red }')
  })
  it('wraps each skill, so a theme can show them as tags, and reads the same', () => {
    const skills = { heading: 'SKILLS', entries: [{ title: '', dates: '', lines: ['Cloud: AWS, Docker', 'No label, here'], bullets: [] }] }
    const { container } = render(<ResumePaper resume={{ ...resume, sections: [skills] }} theme={theme()} />)
    expect([...container.querySelectorAll('.paper-skill')].map((s) => s.textContent)).toEqual(['AWS', 'Docker'])
    expect([...container.querySelectorAll('.paper-line')].map((l) => l.textContent)).toEqual(['Cloud: AWS, Docker', 'No label, here'])
  })
  it('gives the printed sheet the margins of its theme', () => {
    const { container } = render(<ResumePaper resume={resume} theme={theme()} print />)
    expect(container.querySelector<HTMLElement>('.paper')!.style.getPropertyValue('--page-x')).toBe('0.7in')
  })
  it('has no side column otherwise', () => {
    const { container } = render(<ResumePaper resume={resume} theme={theme()} />)
    expect(container.querySelector('.paper-side')).toBeNull()
    expect(container.querySelector('.paper-header')).toHaveTextContent('t@example.com')
  })
  it('puts the contact details where the side column names them', () => {
    const { container } = render(<ResumePaper resume={resume} theme={theme({ side: ['SKILLS', 'CONTACT'] })} />)
    expect(container.querySelector('.paper-side')).toHaveTextContent('SKILLSSKILLS textCONTACTt@example.comTown')
  })
  it('falls back to the default theme', () => {
    const list = [theme(), theme({ id: 'other' })]
    expect(themeOf({ ...resume, theme: 'other' }, list).id).toBe('other')
    expect(themeOf({ ...resume, theme: 'gone' }, list).id).toBe('plain')
    expect(themeOf(resume, list).id).toBe('plain')
  })
  it('offers every theme with a picture of the resume, and reports the one picked', () => {
    const onPick = vi.fn()
    render(<ThemePicker resume={resume} themes={[theme(), theme({ id: 'other', name: 'Other' })]} value="plain" onPick={onPick} />)
    fireEvent.click(screen.getByRole('button', { name: 'Theme' }))
    expect(screen.getByRole('radio', { name: 'Plain' })).toBeChecked()
    fireEvent.click(screen.getByRole('radio', { name: 'Plain' }))
    expect(onPick).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('radio', { name: 'Other' }))
    expect(onPick).toHaveBeenCalledWith('other')
  })
  it('shows what it is given below the themes', () => {
    render(<ThemePicker resume={resume} themes={[theme()]} value="plain" onPick={() => {}} footer={<a href="/themes">Edit</a>} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Theme' }).at(-1)!)
    expect(screen.getByRole('link', { name: 'Edit' })).toBeInTheDocument()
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
  it('rebuilds the skills section from the evidenced inventory', () => {
    const inventory = [
      { name: 'Python', category: 'Languages', tier: 'evidenced' }, { name: 'C#', category: 'Languages', tier: 'evidenced' },
      { name: 'Groovy', category: 'Languages', tier: 'rare' }, { name: 'Docker', category: 'DevOps', tier: 'evidenced' },
      { name: 'Swift', category: 'Mobile', tier: 'rejected' },
    ]
    const previous: Json = [{ name: 'DevOps', keywords: ['Kubernetes'], level: 'x' }, { name: 'Mobile', keywords: ['Swift'] }]
    expect(syncSkills([...inventory, { name: 'Ansible', category: 'DevOps', tier: 'evidenced' }], previous)[0])
      .toEqual({ name: 'DevOps', keywords: ['Ansible', 'Docker'], level: 'x' })  // gone dropped, new added A→Z
    expect(syncSkills(inventory, previous)).toEqual([
      { name: 'DevOps', keywords: ['Docker'], level: 'x' },   // order and other keys kept
      { name: 'Languages', keywords: ['C#', 'Python'] },      // new category last, A→Z, no rare skills
    ])                                                         // Mobile has no evidenced skill left
  })
})

describe('PillPanel', () => {
  it('adds on Enter, removes with ×, and keeps the field when adding is refused', () => {
    const onAdd = vi.fn((label: string) => (label === 'Go' ? 'Go is already in Languages' : undefined))
    const onRemove = vi.fn()
    render(<PillPanel title="Languages" items={[{ key: '0', label: 'Python' }]} onAdd={onAdd} onRemove={onRemove}
      renderEditor={() => null} addPlaceholder="Add skill…" />)
    const field = screen.getByLabelText('Add skill… (Languages)') as HTMLInputElement
    fireEvent.change(field, { target: { value: ' Rust ' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(onAdd).toHaveBeenCalledWith('Rust')
    expect(field.value).toBe('')
    fireEvent.change(field, { target: { value: 'Go' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(field.value).toBe('Go')
    fireEvent.click(screen.getByLabelText('Remove Python'))
    expect(onRemove).toHaveBeenCalledWith('0')
  })
})

describe('job feed facets', () => {
  const f = { ...DEFAULT_FACETS, window: 'week', query: ' python ', level: ['junior'], city: ['Haifa'], years_max: 0, keep_unknown: false }
  it('shows a chip per value that narrows the feed', () => {
    expect(activeChips(f).map((c) => c.label)).toEqual(['Posted: Past week', 'Text: “python”', 'Junior / entry', 'Haifa', 'No experience asked'])
    expect(activeChips(DEFAULT_FACETS)).toEqual([])
  })
  it('the default country shows no chip until the country choice changes', () => {
    const abroad = { ...DEFAULT_FACETS, country: ['Israel', 'Germany'] }
    const chips = activeChips(abroad)
    expect(chips.map((c) => c.label)).toEqual(['Israel', 'Germany'])
    expect(dropChip(abroad, chips[1]).country).toEqual(['Israel'])
    expect(clearedFacets(abroad).country).toEqual(['Israel'])
  })
  it('removing a chip drops only its value', () => {
    const [, , level, city] = activeChips(f)
    expect(dropChip(f, level).level).toEqual([])
    expect(dropChip(f, city)).toEqual({ ...f, city: [] })
    expect(dropChip(f, activeChips(f)[0]).window).toBe('two_weeks')
    expect(clearedFacets(f)).toEqual({ ...DEFAULT_FACETS, keep_unknown: false })
  })
  it('offers choices in the fixed order, or by count, keeping picked ones', () => {
    expect(facetOptions('level', { senior: 3, junior: 1, '': 4 }, ['student'])).toEqual(['student', 'junior', 'senior'])
    expect(facetOptions('city', { Haifa: 1, 'Tel Aviv': 5, Eilat: 0 }, ['Eilat'])).toEqual(['Tel Aviv', 'Haifa', 'Eilat'])
  })
  it('reads lists one per line and dates as days ago', () => {
    expect(fromLines(' Senior \n\nבכיר\n')).toEqual(['Senior', 'בכיר'])
    const now = new Date('2026-12-04T10:00:00Z')
    expect([ago('2026-12-04T01:00:00Z', now), ago('2026-12-03T09:00:00Z', now), ago('2026-12-01T10:00:00Z', now)]).toEqual(['today', 'yesterday', '3 days ago'])
  })
})
