// The resume as the workspace shows it while something is being previewed (an edit, shortened text).
import type { Bullet, JobView, Resume, Theme } from '@/api/types'

export interface PreviewItem { slot: string; label: string; text: string }

/** Text shown on the sheet before it is saved, and how to save it (absent when there is nothing to save). */
export interface Preview { items: PreviewItem[]; commit?: () => Promise<JobView> }

/** A copy of the resume with each previewed slot (the summary or a bullet) showing its preview text. */
export function withPreview(resume: Resume, items: PreviewItem[]): Resume {
  const by = new Map(items.map((i) => [i.slot, i]))
  const swap = <T extends Bullet>(b: T): T => {
    const p = by.get(b.slot)
    return p ? { ...b, label: p.label, text: p.text } : b
  }
  return {
    ...resume,
    summary: swap(resume.summary),
    sections: resume.sections.map((s) => ({
      ...s, entries: s.entries.map((e) => ({ ...e, bullets: e.bullets.map(swap) })),
    })),
  }
}

/** The resume's theme; the default (the first) when it has none, or one that is gone. */
export const themeOf = (resume: Resume, themes: Theme[]) => themes.find((t) => t.id === resume.theme) ?? themes[0]

/** The entry a slot's sentence is under, '' for the summary. */
export const entryOf = (resume: Resume, slot: string) =>
  resume.sections.flatMap((s) => s.entries).find((e) => e.bullets.some((b) => b.slot === slot))?.title ?? ''

/** Whether the resume still has this slot (the summary or a bullet). */
export const hasSlot = (resume: Resume, slot: string) =>
  resume.summary.slot === slot || resume.sections.some((s) => s.entries.some((e) => e.bullets.some((b) => b.slot === slot)))
