// Where a theme puts the resume's parts. The look is CSS; this is the only structure a theme can change.
import type { Resume, Theme } from '@/api/types'

/** What `side` in a theme names to move the contact details out of the header. */
export const CONTACT = 'CONTACT'

/** The sections in their usual order (tools/generate.py). The summary is always above them. */
export const SECTIONS = ['PROFESSIONAL EXPERIENCE', 'PROJECTS', 'EDUCATION & CERTIFICATIONS', 'MILITARY SERVICE', 'SKILLS']

type Section = Resume['sections'][number]

/** The sections in the theme's order: `first` ones lead the main column, `side` ones leave it, the rest keep their place. */
export function arrange(sections: Section[], theme: Pick<Theme, 'first' | 'side'>): { main: Section[]; side: Section[] } {
  const named = (headings: string[]) => headings.flatMap((h) => sections.filter((s) => s.heading === h))
  const moved = new Set([...theme.first, ...theme.side])
  return { main: [...named(theme.first), ...sections.filter((s) => !moved.has(s.heading))], side: named(theme.side) }
}

/** Every section, in order, in the column it is in. The contact details are in `side` or, in the header, in neither. */
export interface Layout { main: string[]; side: string[] }

export const layoutOf = ({ first, side }: Pick<Theme, 'first' | 'side'>): Layout =>
  ({ main: [...first, ...SECTIONS.filter((h) => !first.includes(h) && !side.includes(h))], side })

/** The layout as a theme says it: `first` ends where the rest follow in their usual order. */
export function fromLayout({ main, side }: Layout): Pick<Theme, 'first' | 'side'> {
  let end = main.length
  while (end > 1 && SECTIONS.indexOf(main[end - 2]) < SECTIONS.indexOf(main[end - 1])) end--
  return { first: end > 1 ? main.slice(0, end - 1) : [], side }
}
