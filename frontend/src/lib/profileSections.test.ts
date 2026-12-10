import { describe, expect, it } from 'vitest'
import type { Obj } from './profile'
import { addEntry, addFacts, applyDraft, entryHeadline, fieldLabel, isFactList, newEntryId, unconfirmedCount } from './profileSections'

const profile = (): Obj => ({
  basics: { name: 'Test' },
  work: [
    { id: 'ruppin_ta', name: 'Ruppin', position: 'TA', startDate: '2024', endDate: 'Present', aliases: [], he: { name: 'רופין' },
      facts: [{ id: 'ruppin_ta.grading', text: 'Graded exams.', status: 'verified' }] },
    { id: 'dell', name: 'Dell', position: 'Support', startDate: '2019', endDate: '2020', aliases: [], he: { name: 'דל' },
      facts: [{ id: 'dell.fact1', text: 'Fixed laptops.', status: 'unconfirmed' }] },
  ],
  military: [], education: [], certificates: [],
  projects: [{ id: 'orchard', name: 'Orchard', type: 'Course project', facts: [] }],
  skills: [{ name: 'Testing', keywords: ['Selenium'] }],
  skillInventory: [{ name: 'Selenium', category: 'Testing', tier: 'evidenced', evidence: [], resumeCount: 1 }],
})

describe('profile sections', () => {
  it('labels any key in plain words', () => {
    expect(fieldLabel('work', 'position')).toBe('Title')
    expect(fieldLabel('work', 'dateNote')).toBe('Note about the dates')
    expect(fieldLabel('projects', 'resumeRule')).toBe('Resume rule')
    expect(fieldLabel(undefined, 'coursesDetailed')).toBe('Courses detailed')
  })

  it('shows an entry as a title and a line of place and years', () => {
    const [ruppin] = profile().work as Obj[]
    expect(entryHeadline('work', ruppin)).toEqual({ title: 'TA', subtitle: 'Ruppin · 2024 – Present' })
    expect(entryHeadline('projects', { id: 'x', name: '', type: 'Hackathon' })).toEqual({ title: 'Untitled project', subtitle: 'Hackathon' })
    expect(entryHeadline('certificates', { name: 'AWS', issuer: 'Amazon', date: '2023' })).toEqual({ title: 'AWS', subtitle: 'Amazon · 2023' })
  })

  it('counts the facts still to check and tells fact lists from plain lists', () => {
    expect(unconfirmedCount((profile().work as Obj[])[1])).toBe(1)
    expect(isFactList([{ id: 'a.1', text: 'x', status: 'verified' }])).toBe(true)
    expect(isFactList(['שורה בעברית'])).toBe(false)
  })

  it('makes a unique id from the name, or from the section when the name has no Latin letters', () => {
    const p = profile()
    expect(newEntryId(p, 'work', 'Acme Ltd.')).toBe('acme_ltd')
    expect(newEntryId(p, 'work', 'Dell')).toBe('dell_2')
    expect(newEntryId(p, 'work', 'אינטל')).toBe('work_3')
  })
})

describe('adding to the profile', () => {
  it('adds a job with every field the generator reads, placed by year, with fact ids under it', () => {
    const { profile: p, id } = addEntry(profile(), 'work', { position: 'QA', name: 'Acme', startDate: '2022', endDate: '2023' },
      [{ text: 'Wrote tests.', status: 'verified' }, { text: ' ', status: 'verified' }, { text: 'Ran CI.', status: 'verified' }])
    expect(id).toBe('acme')
    const work = p.work as Obj[]
    expect(work.map((e) => e.id)).toEqual(['ruppin_ta', 'acme', 'dell'])
    expect(work[1]).toEqual({
      id: 'acme', name: 'Acme', position: 'QA', startDate: '2022', endDate: '2023', aliases: [], he: { name: '' },
      facts: [{ id: 'acme.fact1', text: 'Wrote tests.', status: 'verified' }, { id: 'acme.fact2', text: 'Ran CI.', status: 'verified' }],
    })
  })

  it('puts new projects and entries without a year first, and fills a new section from its template', () => {
    expect((addEntry(profile(), 'projects', { name: 'Bot' }, []).profile.projects as Obj[]).map((e) => e.id)).toEqual(['bot', 'orchard'])
    const cert = (addEntry(profile(), 'certificates', { name: 'AWS CP' }, []).profile.certificates as Obj[])[0]
    expect(cert).toEqual({ id: 'aws_cp', name: 'AWS CP', issuer: '', date: '', type: '', note: '', facts: [] })
  })

  it('adds facts to an entry with ids that are not taken', () => {
    const p = addFacts(profile(), 'dell', ['Replaced disks.', 'Wrote a guide.'], 'verified')
    expect((p.work as Obj[])[1].facts).toEqual([
      { id: 'dell.fact1', text: 'Fixed laptops.', status: 'unconfirmed' },
      { id: 'dell.fact2', text: 'Replaced disks.', status: 'verified' },
      { id: 'dell.fact3', text: 'Wrote a guide.', status: 'verified' },
    ])
  })

  it('applies the picked AI suggestions: facts, entries and skills', () => {
    const { profile: p, firstId } = applyDraft(profile(), {
      facts: [{ entity: 'dell', text: 'Wrote a guide.', status: 'unconfirmed' }],
      entries: [{ section: 'work', fields: { position: 'QA', name: 'Acme', startDate: '2025', endDate: 'Present', he: { name: 'אקמי' } },
        facts: [{ text: 'Built a suite.', status: 'verified' }] }],
      skills: [{ name: 'Playwright', category: 'Testing', tier: 'evidenced' }, { name: 'Go', category: 'Languages', tier: 'listed' }],
    })
    expect(firstId).toBe('work:acme')
    const work = p.work as Obj[]
    expect(work[0]).toMatchObject({ id: 'acme', he: { name: 'אקמי' }, facts: [{ id: 'acme.fact1', text: 'Built a suite.', status: 'verified' }] })
    expect((work[2].facts as Obj[])[1]).toEqual({ id: 'dell.fact2', text: 'Wrote a guide.', status: 'unconfirmed' })
    expect((p.skillInventory as Obj[]).map((s) => s.name)).toEqual(['Selenium', 'Playwright', 'Go'])
    expect(p.skills).toEqual([{ name: 'Testing', keywords: ['Selenium', 'Playwright'] }])  // only evidenced skills are listed
  })

  it('keeps only profile fields from the picked suggestions (not the review screen\'s own state)', () => {
    const picked = { on: true }
    const { profile: p } = applyDraft(profile(), {
      facts: [{ ...picked, entity: 'dell', text: 'Wrote a guide.', status: 'verified' }],
      entries: [{ ...picked, section: 'projects', fields: { name: 'Bot' }, facts: [{ ...picked, text: 'Built it.', status: 'verified' }] }],
      skills: [{ ...picked, name: 'Go', category: 'Languages', tier: 'listed' }],
    })
    expect((p.skillInventory as Obj[])[1]).toEqual({ name: 'Go', category: 'Languages', tier: 'listed', evidence: [], resumeCount: 0 })
    expect((p.projects as Obj[])[0]).not.toHaveProperty('on')
    expect((p.projects as Obj[])[0].facts).toEqual([{ id: 'bot.fact1', text: 'Built it.', status: 'verified' }])
  })
})
