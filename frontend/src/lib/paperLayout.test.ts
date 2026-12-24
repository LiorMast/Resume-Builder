import { describe, expect, it } from 'vitest'
import { fromLayout, layoutOf, SECTIONS } from './paperLayout'

const [WORK, PROJECTS, EDUCATION, MILITARY, SKILLS] = SECTIONS

describe('layoutOf and fromLayout', () => {
  it.each([
    [{ first: [], side: [] }, [WORK, PROJECTS, EDUCATION, MILITARY, SKILLS]],
    [{ first: [EDUCATION], side: [] }, [EDUCATION, WORK, PROJECTS, MILITARY, SKILLS]],
    [{ first: [], side: ['CONTACT', SKILLS, EDUCATION] }, [WORK, PROJECTS, MILITARY]],
    [{ first: [SKILLS, PROJECTS], side: [EDUCATION] }, [SKILLS, PROJECTS, WORK, MILITARY]],
  ])('turns %j into whole lists and back', (theme, main) => {
    expect(layoutOf(theme)).toEqual({ main, side: theme.side })
    expect(fromLayout(layoutOf(theme))).toEqual(theme)
  })
  it('names only the sections that are out of their usual place', () => {
    expect(fromLayout({ main: [WORK, EDUCATION, PROJECTS, MILITARY, SKILLS], side: [] })).toEqual({ first: [WORK, EDUCATION], side: [] })
    expect(fromLayout({ main: [], side: [...SECTIONS] })).toEqual({ first: [], side: [...SECTIONS] })
  })
})
