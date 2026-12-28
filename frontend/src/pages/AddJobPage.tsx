import { useMutation } from '@tanstack/react-query'
import { Check, ExternalLink, Loader2, RotateCw, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, ApiError } from '@/api/client'
import { toastError } from '@/api/hooks'
import type { Duplicates, JobView, PostingRead } from '@/api/types'
import { PageHeader } from '@/components/PageHeader'
import { PasteDropzone } from '@/components/PasteDropzone'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { shortDate } from '@/lib/format'
import { usePhone } from '@/lib/usePhone'
import { useFollowBoard } from '@/features/feed/useFollowBoard'
import { LinkStart } from '@/features/jobs/LinkStart'
import { openBeside, readScreenshot } from '@/features/jobs/posting'

type Field = 'title' | 'company' | 'location'
const FIELDS: { key: Field; label: string; placeholder: string }[] = [
  { key: 'title', label: 'Job title', placeholder: 'e.g. Backend Engineer' },
  { key: 'company', label: 'Company (if known)', placeholder: 'e.g. Capsule Solutions' },
  { key: 'location', label: 'Location (if known)', placeholder: 'e.g. Tel Aviv' },
]

const withScheme = (link: string) => (link.includes('://') ? link : `https://${link}`)

export function AddJobPage() {
  const navigate = useNavigate()
  const phone = usePhone()  // no room for the job page beside this one, and no Ctrl+V or dragging
  const [step, setStep] = useState<'start' | 'details'>('start')
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [fields, setFields] = useState<Record<Field, string>>({ title: '', company: '', location: '' })
  const [sure, setSure] = useState<Record<Field, boolean>>({ title: false, company: false, location: false })
  const touched = useRef(new Set<Field>())
  const [read, setRead] = useState<PostingRead | null>(null)
  const [dupes, setDupes] = useState<Duplicates>({ link: null, similar: [] })
  const [keepBoth, setKeepBoth] = useState(false)
  const board = useFollowBoard()

  function reset() {
    setStep('start'); setUrl(''); setText(''); setRead(null); setKeepBoth(false)
    setFields({ title: '', company: '', location: '' }); setSure({ title: false, company: false, location: false })
    setDupes({ link: null, similar: [] }); touched.current.clear()
  }

  function take(r: PostingRead, fromText = false) {
    setFields((f) => {
      const next = { ...f }
      for (const { key } of FIELDS) if (!touched.current.has(key) && (r[key] || !fromText)) next[key] = r[key]
      return next
    })
    setSure((s) => {
      const next = { ...s }
      for (const { key } of FIELDS) if (!touched.current.has(key)) next[key] = r.sure[key] && !!r[key]
      return next
    })
    setDupes(r.duplicates)
  }

  const fetchLink = useMutation({
    mutationFn: (link: string) => api<PostingRead>('/postings/fetch', { json: { url: link } }),
    onSuccess: (r, link) => {
      setRead(r); setText(r.text); take(r); setStep('details')
      if (!r.complete && !phone) openBeside(withScheme(link))
      board.offer(link, r.company)
    },
    onError: toastError,
  })

  function startWith(link: string) {
    setUrl(link)
    setStep('details')
    fetchLink.mutate(link)
  }

  // Pasted or edited text: guess the fields we are not sure about, and look for duplicates.
  useEffect(() => {
    if (step !== 'details' || !text.trim() || text === read?.text) return
    const t = setTimeout(() => {
      api<PostingRead>('/postings/guess', { json: { text, url } })
        .then((r) => take({ ...r, sure: { title: sure.title, company: sure.company, location: sure.location } }, true))
        .catch(() => {})
    }, 500)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, step])

  const create = useMutation({
    mutationFn: () => api<JobView>('/jobs', { json: { url, posting: text, ...fields } }),
    onSuccess: (view) => navigate(`/jobs/${view.job.id}`),
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) {
        setDupes((d) => ({ ...d, link: { id: e.data.job_id as number, title: String(e.data.title), company: String(e.data.company) } }))
      } else toastError(e)
    },
  })

  const addLinkTo = useMutation({
    mutationFn: (jobId: number) => api<JobView>(`/jobs/${jobId}/links`, { json: { url } }),
    onSuccess: (view) => navigate(`/jobs/${view.job.id}`),
    onError: toastError,
  })

  const similar = !keepBoth && !dupes.link ? dupes.similar[0] : undefined
  const goTo = (id: number) => navigate(`/jobs/${id}`)
  const incomplete = read && (read.error || !read.complete)

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Found a job? Let's add it 👍"
        description={step === 'start' ? "Paste the link and we'll bring in the details." : 'Check the posting, fill in what we missed, and add it.'} />

      {step === 'start' ? (
        <LinkStart autoFocus onLink={startWith} onPaste={() => setStep('details')} />
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
          <section className="space-y-3 rounded-lg border bg-card p-4">
            <div>
              <h3 className="font-medium">The posting</h3>
              <p className="text-muted-foreground text-[13px]">
                {read ? `This is what we read from the job page. Anything missing? Copy it from ${phone ? 'that page' : 'the page that opened beside this one'} and paste it here.`
                  : 'Paste the whole posting, or a screenshot of it.'}
              </p>
            </div>
            <div className="flex gap-2 max-md:flex-wrap">
              <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Job link (optional)" aria-label="Job link" dir="ltr" />
              <Button type="button" variant="outline" disabled={!url.trim() || fetchLink.isPending} onClick={() => fetchLink.mutate(url)}>
                {fetchLink.isPending ? <Loader2 className="animate-spin" /> : <RotateCw />}Reload
              </Button>
              {phone ? url.trim() && (
                <Button asChild variant="outline"><a href={withScheme(url.trim())} target="_blank" rel="noreferrer"><ExternalLink />Open the page</a></Button>
              ) : (
                <Button type="button" variant="outline" disabled={!url.trim()} onClick={() => openBeside(withScheme(url))}>
                  <ExternalLink />Open beside
                </Button>
              )}
            </div>
            {incomplete && (
              <p className="bg-warn/10 flex gap-2 rounded-md p-2.5 text-[13px]">
                <TriangleAlert className="text-warn mt-0.5 size-4 shrink-0" />
                <span>
                  {read.error ? `We couldn't read the page: ${read.error} ` : "We couldn't read the whole posting from the site. This happens on protected sites. "}
                  {phone ? 'Open the page, copy the posting and paste it here in full, or choose a screenshot of it.'
                    : 'Select the posting in the window beside this one, copy it, and paste it here in full.'}
                </span>
              </p>
            )}
            {fetchLink.isPending ? (
              <div className="text-muted-foreground flex h-40 items-center justify-center gap-2 rounded-lg border-2 border-dashed"><Loader2 className="size-4 animate-spin" />Reading the job page…</div>
            ) : (
              <PasteDropzone value={text} onChange={setText} readImage={readScreenshot} autoFocus={!read}
                placeholder={phone ? 'Paste the posting text here' : 'Paste the posting text or a screenshot here (Ctrl+V), or drag an image in…'} />
            )}
          </section>

          <section className="space-y-3 rounded-lg border bg-card p-4">
            <h3 className="font-medium">Fill in what we're not sure about</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              {FIELDS.map((f) => (
                <label key={f.key} className={f.key === 'location' ? 'sm:col-span-2' : ''}>
                  <span className="mb-1 flex items-center gap-1 text-[13px] font-medium">
                    {f.label}{f.key === 'title' && <span className="text-bad">*</span>}
                    {sure[f.key] && <span className="text-ok inline-flex items-center gap-0.5 text-xs font-normal"><Check className="size-3" />from the page</span>}
                  </span>
                  <Input value={fields[f.key]} placeholder={f.placeholder} dir="auto" required={f.key === 'title'}
                    onChange={(e) => { touched.current.add(f.key); setFields({ ...fields, [f.key]: e.target.value }) }} />
                </label>
              ))}
            </div>
          </section>

          {dupes.link && (
            <p className="bg-primary/8 flex flex-wrap items-center gap-2 rounded-md p-3 text-[13px]">
              <span className="flex-1" dir="auto">You already have this job: <b>{dupes.link.title}{dupes.link.company && ` at ${dupes.link.company}`}</b>.</span>
              <Button type="button" size="sm" onClick={() => goTo(dupes.link!.id)}>Open it</Button>
            </p>
          )}
          {similar && (
            <p className="bg-primary/8 flex flex-wrap items-center gap-2 rounded-md p-3 text-[13px]">
              <span className="flex-1" dir="auto">
                This looks like <b>{similar.title}{similar.company && ` at ${similar.company}`}</b>, added {shortDate(similar.created_at)}.
              </span>
              <Button type="button" size="sm" variant="outline" className="bg-card" onClick={() => goTo(similar.id)}>Open it</Button>
              {url.trim() && <Button type="button" size="sm" variant="outline" className="bg-card" onClick={() => addLinkTo.mutate(similar.id)}>Add this link to it</Button>}
              <Button type="button" size="sm" variant="ghost" onClick={() => setKeepBoth(true)}>Keep both</Button>
            </p>
          )}

          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={reset}>Start over</Button>
            <Button type="submit" disabled={!fields.title.trim() || create.isPending || !!dupes.link}>
              {create.isPending && <Loader2 className="animate-spin" />}Add job
            </Button>
          </div>
        </form>
      )}
      {board.dialog}
    </div>
  )
}
