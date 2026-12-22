// Where a theme puts the resume's parts. The look is CSS; this is the only structure a theme can change.
import type { Resume, Theme } from '@/api/types'

/** What `side` in a theme names to move the contact details out of the header. */
export const CONTACT = 'CONTACT'

type Section = Resume['sections'][number]

/** The sections in the theme's order: `first` ones lead the main column, `side` ones leave it, the rest keep their place. */
export function arrange(sections: Section[], theme: Pick<Theme, 'first' | 'side'>): { main: Section[]; side: Section[] } {
  const named = (headings: string[]) => headings.flatMap((h) => sections.filter((s) => s.heading === h))
  const moved = new Set([...theme.first, ...theme.side])
  return { main: [...named(theme.first), ...sections.filter((s) => !moved.has(s.heading))], side: named(theme.side) }
}
