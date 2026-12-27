import { Fragment } from 'react'
import type { Bullet, Entry, Resume, Theme } from '@/api/types'
import { arrange, CONTACT } from '@/lib/paperLayout'
import { cn } from '@/lib/utils'
import { Marked } from './Marked'
import { StatusBadge } from './StatusBadge'

interface Props {
  resume: Resume
  theme: Theme
  /** Marks a keyword's occurrences, like a highlighter. */
  highlight?: RegExp | null
  /** Editable mode: renders each summary/bullet through this (to add tools around it). */
  renderItem?: (item: Bullet, content: React.ReactNode) => React.ReactNode
  /** Editable mode: renders the resume's title. */
  renderTitle?: (content: React.ReactNode) => React.ReactNode
  /** Editable mode: extra content after an entry's bullets (e.g. "Add bullet"). */
  renderEntryEnd?: (entity: string) => React.ReactNode
  /** Editable mode: renders the title row of an entry that has an entity (a job, project or service). */
  renderEntryTitle?: (entity: string, content: React.ReactNode) => React.ReactNode
  /** Editable mode: renders a SKILLS line that has a category ("Cloud: AWS, GCP"). */
  renderSkill?: (label: string, content: React.ReactNode) => React.ReactNode
  /** As the PDF shows it: no status tags, and the theme's margins; give it the page's width. */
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

/** The resume as it will print: name, contact, title, summary and sections, on a white sheet, in the theme's look. The
 *  class names here are what a theme's CSS styles, so renaming one means changing the themes too. */
export function ResumePaper({ resume, theme, highlight, renderTitle, renderItem, renderEntryEnd, renderEntryTitle, renderSkill, print, selected, className, style }: Props) {
  const { main, side } = arrange(resume.sections, theme)
  const contactAside = theme.side.includes(CONTACT)
  const wrap = (item: Bullet, content: React.ReactNode) => (renderItem ? renderItem(item, content) : content)

  const title = <Marked text={resume.title} pattern={highlight} />
  const contact = <p className="paper-contact">{resume.contact.map((c) => <span key={c}>{c}</span>)}</p>

  const line = (heading: string, text: string) => {
    const [label, rest] = heading === 'SKILLS' && text.includes(': ') ? text.split(/: (.*)/s) : ['', text]
    const content = (
      <p className="paper-line">
        {label && <b>{label}: </b>}
        {label ? rest.split(', ').map((skill, i) => (
          <Fragment key={skill}>
            {i > 0 && <><span className="paper-comma">,</span>{' '}</>}
            <span className="paper-skill"><Marked text={skill} pattern={highlight} /></span>
          </Fragment>
        )) : <Marked text={rest} pattern={highlight} />}
      </p>
    )
    return <Fragment key={text}>{label && renderSkill ? renderSkill(label, content) : content}</Fragment>
  }

  const entry = (heading: string, e: Entry, i: number) => {
    const head = e.title && (
      <p className="paper-entry-head">
        <span><Marked text={e.title} pattern={highlight} /></span>
        {e.dates && <span className="paper-dates">{e.dates}</span>}
      </p>
    )
    return (
      <div key={e.entity ?? `${e.title}-${i}`} className="paper-entry">
        {head && e.entity && renderEntryTitle ? renderEntryTitle(e.entity, head) : head}
        {e.lines.filter(Boolean).map((text) => line(heading, text))}
        {e.bullets.length > 0 && (
          <ul>
            {e.bullets.map((b) => (
              <li key={b.slot} className={cn(selected === b.slot && 'bg-primary/8')}>
                {wrap(b, <ItemText item={b} highlight={highlight} print={print} />)}
              </li>
            ))}
          </ul>
        )}
        {e.entity && renderEntryEnd?.(e.entity)}
      </div>
    )
  }

  const section = ({ heading, entries }: Resume['sections'][number]) => (
    <section key={heading} className="paper-section">
      <h2>{heading}</h2>
      {entries.map((e, i) => entry(heading, e, i))}
    </section>
  )

  const { x, y } = theme.margins
  const margins = print ? { '--page-x': `${x}in`, '--page-y': `${y}in` } as React.CSSProperties : undefined
  return (
    <article className={cn('paper', print && 'paper-print', className)} data-theme={theme.id} style={{ ...margins, ...style }} dir="ltr">
      <style>{`.paper[data-theme="${theme.id}"] {\n${theme.css}\n}`}</style>
      <header className="paper-header">
        <h1>{resume.name}</h1>
        {!contactAside && contact}
        <p className="paper-title">{renderTitle ? renderTitle(title) : title}</p>
      </header>
      <div className="paper-body">
        <div className="paper-main">
          {resume.summary.text && (
            <section className="paper-section">
              <h2>PROFESSIONAL SUMMARY</h2>
              {wrap(resume.summary, (
                <p className={cn('paper-summary', selected === resume.summary.slot && 'bg-primary/8')}>
                  <ItemText item={resume.summary} highlight={highlight} print={print} />
                </p>
              ))}
            </section>
          )}
          {main.map(section)}
        </div>
        {theme.side.length > 0 && (
          <div className="paper-side">
            {theme.side.map((h) => (h === CONTACT
              ? <section key={h} className="paper-section"><h2>{h}</h2>{contact}</section>
              : side.filter((s) => s.heading === h).map(section)))}
          </div>
        )}
      </div>
    </article>
  )
}
