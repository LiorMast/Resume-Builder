import { Fragment } from 'react'
import type { Bullet, Resume } from '@/api/types'
import { cn } from '@/lib/utils'
import { Marked } from './Marked'
import { StatusBadge } from './StatusBadge'

interface Props {
  resume: Resume
  /** Marks a keyword's occurrences, like a highlighter. */
  highlight?: RegExp | null
  /** Editable mode: renders each summary/bullet through this (to add tools around it). */
  renderItem?: (item: Bullet, content: React.ReactNode) => React.ReactNode
  /** Editable mode: extra content after an entry's bullets (e.g. "Add bullet"). */
  renderEntryEnd?: (entity: string) => React.ReactNode
  /** Editable mode: renders the title row of an entry that has an entity (a job, project or service). */
  renderEntryTitle?: (entity: string, content: React.ReactNode) => React.ReactNode
  /** Editable mode: renders a SKILLS line that has a category ("Cloud: AWS, GCP"). */
  renderSkill?: (label: string, content: React.ReactNode) => React.ReactNode
  /** As the downloaded file shows it: no status tags. */
  print?: boolean
  selected?: string | null
  className?: string
  style?: React.CSSProperties
}

function ItemText({ item, highlight, print }: { item: Bullet; highlight?: RegExp | null; print?: boolean }) {
  return (
    <>
      {item.label && <b><Marked text={item.label} pattern={highlight} />: </b>}
      <Marked text={item.text} pattern={highlight} />
      {!print && item.status !== 'verified' && <StatusBadge status={item.status} className="ml-1.5 align-[1px] font-sans text-[11px]" />}
    </>
  )
}

/** The resume as it will print: name, contact, title, summary and sections, on a white sheet. */
export function ResumePaper({ resume, highlight, renderItem, renderEntryEnd, renderEntryTitle, renderSkill, print, selected, className, style }: Props) {
  const wrap = (item: Bullet, content: React.ReactNode) => (renderItem ? renderItem(item, content) : content)
  const wrapTitle = (entity: string | undefined, content: React.ReactNode) =>
    (entity && renderEntryTitle ? renderEntryTitle(entity, content) : content)
  return (
    <article className={cn('paper', className)} style={style} dir="ltr">
      <h1 className="text-center text-[26px] leading-tight font-bold">{resume.name}</h1>
      <p className="text-center text-[12.5px] text-[#444]">{resume.contact.join(' | ')}</p>
      <p className="mt-1 text-center text-[16px] font-bold"><Marked text={resume.title} pattern={highlight} /></p>

      {resume.summary.text && (
        <section>
          <h2>PROFESSIONAL SUMMARY</h2>
          {wrap(resume.summary, (
            <p className={cn(selected === resume.summary.slot && 'bg-primary/8')}>
              <ItemText item={resume.summary} highlight={highlight} print={print} />
            </p>
          ))}
        </section>
      )}

      {resume.sections.map((sec) => (
        <section key={sec.heading}>
          <h2>{sec.heading}</h2>
          {sec.entries.map((e, i) => (
            <div key={e.entity ?? `${e.title}-${i}`} className="mb-2">
              {e.title && wrapTitle(e.entity, (
                <p className="flex justify-between gap-4 font-bold">
                  <span><Marked text={e.title} pattern={highlight} /></span>
                  {e.dates && <span className="shrink-0 font-normal">{e.dates}</span>}
                </p>
              ))}
              {e.lines.filter(Boolean).map((line) => {
                const [label, rest] = sec.heading === 'SKILLS' && line.includes(': ') ? line.split(/: (.*)/s) : ['', line]
                const content = (
                  <p>
                    {label && <b>{label}: </b>}
                    <Marked text={rest} pattern={highlight} />
                  </p>
                )
                return <Fragment key={line}>{label && renderSkill ? renderSkill(label, content) : content}</Fragment>
              })}
              {e.bullets.length > 0 && (
                <ul className="list-disc pl-5">
                  {e.bullets.map((b) => (
                    <li key={b.slot} className={cn(selected === b.slot && 'bg-primary/8')}>
                      {wrap(b, <ItemText item={b} highlight={highlight} print={print} />)}
                    </li>
                  ))}
                </ul>
              )}
              {e.entity && renderEntryEnd?.(e.entity)}
            </div>
          ))}
        </section>
      ))}
    </article>
  )
}
