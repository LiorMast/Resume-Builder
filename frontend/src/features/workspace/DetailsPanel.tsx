import { ExternalLink, Mail, Phone, Plus, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import { useJobChange, useVersions } from '@/api/hooks'
import type { Contact, JobView } from '@/api/types'
import { InlineEdit } from '@/components/InlineEdit'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { dateTime, shortDate } from '@/lib/format'

const BLANK: Contact = { name: '', role: '', email: '', phone: '' }

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="space-y-2"><h3 className="text-[13px] font-medium">{title}</h3>{children}</section>
}

/** Everything about the application that is not the resume: sent version, notes, contacts, links. */
export function DetailsPanel({ view }: { view: JobView }) {
  const { job } = view
  const change = useJobChange(job.id)
  const patch = (json: object) => change.mutate(() => api<JobView>(`/jobs/${job.id}`, { method: 'PATCH', json }))
  const { data: versions = [] } = useVersions(job.id)
  const [notes, setNotes] = useState(job.notes)
  const [contacts, setContacts] = useState<Contact[]>(job.contacts)
  const [newLink, setNewLink] = useState('')
  useEffect(() => setNotes(job.notes), [job.notes])
  useEffect(() => setContacts(job.contacts), [job.contacts])

  // Notes save themselves a moment after you stop typing.
  useEffect(() => {
    if (notes === job.notes) return
    const t = setTimeout(() => patch({ notes }), 800)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [notes])

  const saveContacts = (next = contacts) => JSON.stringify(next) !== JSON.stringify(job.contacts) && patch({ contacts: next })
  const sent = versions.find((v) => v.id === job.sent_version_id)

  return (
    <div className="space-y-6">
      <Section title="The resume you sent">
        {sent ? (
          <p className="text-[13px]"><span className="text-ok font-medium">Sent {shortDate(job.sent_at)}</span>: the version saved {dateTime(sent.saved_at)}.</p>
        ) : (
          <p className="text-muted-foreground text-[13px]">Not marked yet. Download or save a version, then mark it as sent here.</p>
        )}
        {versions.length > 0 && (
          <select aria-label="The version you sent" value={job.sent_version_id ?? ''}
            className="bg-card h-8 w-full rounded-md border px-2 text-[13px]"
            onChange={(e) => { const id = e.target.value ? Number(e.target.value) : null; change.mutate(() => api<JobView>(`/jobs/${job.id}/sent`, { method: 'PUT', json: { version_id: id } })) }}>
            <option value="">Not sent yet</option>
            {versions.map((v) => <option key={v.id} value={v.id}>Version saved {dateTime(v.saved_at)}</option>)}
          </select>
        )}
      </Section>

      <Section title="Application form link">
        <InlineEdit value={job.apply_url} placeholder="Where Send application fills in the form" className="text-[13px] break-all"
          onSave={(apply_url) => patch({ apply_url })} />
        <p className="text-muted-foreground text-xs">Found on its own for most postings. Set it when the form is somewhere else.</p>
      </Section>

      <Section title="Notes">
        <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={5} dir="auto" className="bg-card"
          placeholder="Who you talked to, what they asked, what's next…" />
        <p className="text-muted-foreground text-xs">{notes === job.notes ? 'Saved' : 'Saving…'}</p>
      </Section>

      <Section title="Contacts">
        {contacts.map((c, i) => (
          <div key={i} className="bg-card space-y-1.5 rounded-md border p-2.5">
            <div className="flex gap-1.5">
              <Input value={c.name} placeholder="Name" dir="auto" className="h-8"
                onChange={(e) => setContacts(contacts.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} onBlur={() => saveContacts()} />
              <Input value={c.role} placeholder="Role, e.g. recruiter" dir="auto" className="h-8"
                onChange={(e) => setContacts(contacts.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))} onBlur={() => saveContacts()} />
              <Button variant="ghost" size="icon-sm" aria-label="Remove contact"
                onClick={() => { const next = contacts.filter((_, j) => j !== i); setContacts(next); saveContacts(next) }}><Trash2 /></Button>
            </div>
            <div className="flex gap-1.5">
              <div className="flex flex-1 gap-1">
                <Input value={c.email} placeholder="Email" type="email" dir="ltr" className="h-8"
                  onChange={(e) => setContacts(contacts.map((x, j) => (j === i ? { ...x, email: e.target.value } : x)))} onBlur={() => saveContacts()} />
                {c.email && <Button asChild variant="ghost" size="icon-sm"><a href={`mailto:${c.email}`} aria-label={`Email ${c.name}`}><Mail /></a></Button>}
              </div>
              <div className="flex flex-1 gap-1">
                <Input value={c.phone} placeholder="Phone" type="tel" dir="ltr" className="h-8"
                  onChange={(e) => setContacts(contacts.map((x, j) => (j === i ? { ...x, phone: e.target.value } : x)))} onBlur={() => saveContacts()} />
                {c.phone && <Button asChild variant="ghost" size="icon-sm"><a href={`tel:${c.phone}`} aria-label={`Call ${c.name}`}><Phone /></a></Button>}
              </div>
            </div>
          </div>
        ))}
        <Button variant="outline" size="sm" className="bg-card" onClick={() => setContacts([...contacts, { ...BLANK }])}><Plus />Add a contact</Button>
      </Section>

      <Section title="Links">
        {job.links.map((l) => (
          <div key={l.id} className="flex items-center gap-1 text-[13px]">
            <a href={l.url} target="_blank" rel="noreferrer" className="text-primary flex min-w-0 flex-1 items-center gap-1.5 hover:underline">
              <ExternalLink className="size-3.5 shrink-0" /><span className="truncate">{l.url}</span>
            </a>
            <Button variant="ghost" size="icon-xs" aria-label="Remove link"
              onClick={() => change.mutate(() => api<JobView>(`/jobs/${job.id}/links/${l.id}`, { method: 'DELETE' }))}><X /></Button>
          </div>
        ))}
        <form className="flex gap-1.5" onSubmit={(e) => {
          e.preventDefault()
          change.mutate(() => api<JobView>(`/jobs/${job.id}/links`, { json: { url: newLink } }), { onSuccess: () => setNewLink('') })
        }}>
          <Input value={newLink} onChange={(e) => setNewLink(e.target.value)} placeholder="Add another link to this job" dir="ltr" className="h-8" />
          <Button size="sm" variant="outline" type="submit" disabled={!newLink.trim()}>Add</Button>
        </form>
      </Section>
    </div>
  )
}
