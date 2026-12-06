// The resume as the workspace shows it while something is being previewed (an edit, shortened text).
import type { Bullet, JobView, Resume } from '@/api/types'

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

/** Whether the resume still has this slot (the summary or a bullet). */
export const hasSlot = (resume: Resume, slot: string) =>
  resume.summary.slot === slot || resume.sections.some((s) => s.entries.some((e) => e.bullets.some((b) => b.slot === slot)))
