import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { api, ApiError } from '@/api/client'
import { keys, toastError, useApplySettings, useMeta, useSettings, useThemes } from '@/api/hooks'
import type { ApplySettings, Options } from '@/api/types'
import { ChoiceSelect } from '@/components/ChoiceSelect'
import { JsonEditor } from '@/components/JsonEditor'
import { PageHeader } from '@/components/PageHeader'
import { Segmented } from '@/components/Segmented'
import { SliderField } from '@/components/SliderField'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { MAX_FIX_TRIES, MODE_LABEL, triesText } from '@/lib/apply'
import { dateTime } from '@/lib/format'
import { OPTION_NUMBERS, PROVIDER_LABELS, PROVIDERS, STATUSES } from '@/lib/labels'

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-4 border-b py-6 last:border-0 md:grid-cols-[260px_minmax(0,1fr)]">
      <div><h2 className="font-semibold">{title}</h2><p className="text-muted-foreground mt-0.5 text-[13px]">{description}</p></div>
      <div className="min-w-0">{children}</div>
    </section>
  )
}

function Defaults({ value }: { value: Options }) {
  const qc = useQueryClient()
  const [o, setO] = useState(value)
  const { data: themes = [] } = useThemes()
  const save = useMutation({
    mutationFn: () => api('/settings', { method: 'PUT', json: { generate_defaults: o } }),
    onSuccess: () => { toast.success('Defaults saved'); qc.invalidateQueries({ queryKey: keys.settings }); qc.invalidateQueries({ queryKey: ['job'] }) },
    onError: toastError,
  })
  return (
    <div className="max-w-sm space-y-3 text-[13px]">
      <div className="space-y-1">
        <p className="font-medium">Also use sentences that are</p>
        {(['unconfirmed', 'unreviewed'] as const).map((s) => (
          <label key={s} className="flex items-center gap-2"><Checkbox checked={o.allow.includes(s)}
            onCheckedChange={(c) => setO({ ...o, allow: c ? [...o.allow, s] : o.allow.filter((x) => x !== s) })} />{s}</label>
        ))}
      </div>
      {OPTION_NUMBERS.map((n) => (
        <label key={n.key} className="flex items-center justify-between gap-3"><span>{n.label}</span>
          <Input type="number" min={n.min} max={n.max} step={n.step} className="bg-card h-8 w-20" value={o[n.key]}
            onChange={(e) => setO({ ...o, [n.key]: Number(e.target.value) })} /></label>
      ))}
      <div className="flex items-center justify-between gap-3"><span>Theme</span>
        <ChoiceSelect label="Theme" value={o.theme} options={Object.fromEntries(themes.map((t) => [t.id, t.name]))} className="w-36"
          onChange={(theme) => setO({ ...o, theme })} /></div>
      <Button size="sm" disabled={save.isPending || JSON.stringify(o) === JSON.stringify(value)} onClick={() => save.mutate()}>Save defaults</Button>
    </div>
  )
}

function Provider({ value }: { value: string }) {
  const { data: meta } = useMeta()
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: (p: string) => api('/settings', { method: 'PUT', json: { llm_provider: p } }),
    onSuccess: () => { toast.success('AI provider saved'); qc.invalidateQueries({ queryKey: keys.settings }) },
    onError: toastError,
  })
  return (
    <div className="max-w-md space-y-1.5 text-[13px]">
      {PROVIDERS.map((p) => (
        <label key={p} className="bg-card flex items-center gap-3 rounded-md border px-3 py-2">
          <input type="radio" name="provider" checked={value === p} onChange={() => save.mutate(p)} className="accent-[var(--primary)]" />
          <span className="flex-1 font-medium">{PROVIDER_LABELS[p]}</span>
          {meta && (meta.providers[p]
            ? <span className="text-ok text-xs">{p === 'claude' ? 'installed' : 'key set'}</span>
            : <span className="text-muted-foreground text-xs">{p === 'claude' ? 'claude not found' : 'no key in .env'}</span>)}
        </label>
      ))}
      <p className="text-muted-foreground pt-1 text-xs">API keys stay in the .env file; they are never stored in the database.</p>
    </div>
  )
}

function Applying() {
  const qc = useQueryClient()
  const { data } = useApplySettings()
  const save = useMutation({
    mutationFn: (patch: Partial<ApplySettings>) => api<ApplySettings>('/apply/settings', { method: 'PUT', json: patch }),
    onSuccess: (r) => { qc.setQueryData(keys.applySettings, r); toast.success('Applying settings saved') },
    onError: toastError,
  })
  if (!data) return null
  const shown = save.isPending ? { ...data, ...save.variables } : data  // a slider stays where it was let go
  const codeTries = Math.min(shown.code_tries, shown.fix_tries)
  return (
    <div className="space-y-3 text-[13px]">
      <div className="flex">
        <Segmented label="How Send application works" value={MODE_LABEL[data.mode]} options={Object.values(MODE_LABEL)}
          onChange={(label) => save.mutate({ mode: label === MODE_LABEL.auto ? 'auto' : 'review' })} />
      </div>
      <label className="flex items-center gap-2">
        <Switch checked={data.show_browser} disabled={save.isPending} onCheckedChange={(show_browser) => save.mutate({ show_browser })} />
        Show the browser while applying
      </label>
      <p className="text-muted-foreground text-xs">Hidden, the browser runs on an invisible screen, and sites' bot checks see it as they would a shown one (without Xvfb installed it runs headless, and they stop applications more often). A captcha puzzle the app can't solve waits for you: “I'm here: run it now” opens it for that application.</p>
      <div className="space-y-2 pt-2">
        <SliderField label="Tries to fix a failed application" value={shown.fix_tries} max={MAX_FIX_TRIES}
          onChange={(fix_tries) => save.mutate({ fix_tries })} />
        {shown.fix_tries > 0 && (
          <SliderField label="Of those, with rewritten code" value={codeTries} max={shown.fix_tries}
            onChange={(code_tries) => save.mutate({ code_tries })} />
        )}
        <p>{triesText(shown.fix_tries, codeTries)}</p>
        <p className="text-muted-foreground text-xs">To find out what went wrong, Claude (<code>claude -p</code>) gets everything about the failed application: the page, screenshots, your answers and contact details, nothing covered. Rewritten code runs on this computer without you seeing it first; it is checked, but not in a sandbox. An application that may have been sent is never sent again, and a changed answer always waits for your review.</p>
      </div>
    </div>
  )
}

function Data() {
  const qc = useQueryClient()
  const { data: meta } = useMeta()
  const { data: parts } = useQuery({ queryKey: ['parts-facets'], queryFn: () => api<{ facets: { status: Record<string, number> } }>('/parts?page_size=1') })
  const run = useMutation({
    mutationFn: (estimate: boolean) => api<{ exit_code: number; output: string }>('/rebuild', { json: { estimate } }),
    onSuccess: (r, estimate) => {
      if (r.exit_code === 0) toast.success(estimate ? 'Estimate ready' : 'Parts rebuilt')
      else toast.error(`The build stopped with code ${r.exit_code}`)
      if (!estimate) qc.invalidateQueries()
    },
    onError: toastError,
  })
  return (
    <div className="space-y-4 text-[13px]">
      <div className="flex flex-wrap gap-2">
        {STATUSES.map((s) => (
          <span key={s} className="bg-card flex items-center gap-2 rounded-md border px-2.5 py-1.5">
            <StatusBadge status={s} /><span className="tabular-nums">{(parts?.facets.status[s] ?? 0).toLocaleString()}</span>
          </span>
        ))}
      </div>
      {meta?.built_at && <p className="text-muted-foreground">Last rebuilt {dateTime(meta.built_at)}.</p>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={run.isPending} onClick={() => run.mutate(false)}>
          {run.isPending && run.variables === false ? <Loader2 className="animate-spin" /> : <RefreshCw />}Rebuild parts
        </Button>
        <Button variant="outline" className="bg-card" disabled={run.isPending} onClick={() => run.mutate(true)}>
          {run.isPending && run.variables === true && <Loader2 className="animate-spin" />}Estimate the AI fact-check cost
        </Button>
      </div>
      <p className="text-muted-foreground">Rebuilding uses cached fact-check verdicts only, so nothing is sent anywhere. To fact-check new sentences with AI, run <code>tools/build_components.py --llm</code> in a terminal.</p>
      {run.data && <pre className="bg-card max-h-80 overflow-auto rounded-md border p-3 text-xs whitespace-pre-wrap">{run.data.output || '(no output)'}</pre>}
    </div>
  )
}

/** A document edited as JSON. A change reaches the resumes `after` a rebuild of the parts, or right away. */
function JsonDoc({ docKey, label, after }: { docKey: string; label: string; after?: 'rebuild' }) {
  const qc = useQueryClient()
  const { data } = useQuery({ queryKey: ['doc', docKey], queryFn: () => api<{ value: unknown }>(`/settings/json/${docKey}`) })
  const [draft, setDraft] = useState<{ value: unknown; valid: boolean } | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const save = useMutation({
    mutationFn: () => api(`/settings/json/${docKey}`, { method: 'PUT', json: { value: draft!.value } }),
    onSuccess: () => {
      toast.success(after === 'rebuild' ? `${label} saved. Rebuild the parts to apply it.` : `${label} saved`)
      setDraft(null)
      setProblems([])
      for (const queryKey of [['doc', docKey], after === 'rebuild' ? keys.meta : ['job']]) qc.invalidateQueries({ queryKey })
    },
    onError: (e) => (e instanceof ApiError && Array.isArray(e.data.problems) ? setProblems(e.data.problems as string[]) : toastError(e)),
  })
  if (!data) return null
  return (
    <div className="space-y-2">
      <JsonEditor label={label} value={data.value} problems={problems} rows={16} onChange={(value, valid) => setDraft({ value, valid })} />
      <Button size="sm" disabled={!draft?.valid || save.isPending} onClick={() => save.mutate()}>Save {label.toLowerCase()}</Button>
    </div>
  )
}

export function SettingsPage() {
  const { data: settings } = useSettings()
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Settings" />
      {settings && <>
        <Section title="Resume defaults" description="How a new job's resume is generated. Each job can change these under Options.">
          <Defaults value={settings.generate_defaults} />
          <p className="text-muted-foreground mt-4 text-[13px]">A resume is headed with its posting's job title. When a posting names none, it gets the Headline of <Link to="/profile" className="text-primary hover:underline">your profile</Link>.</p>
        </Section>
        <Section title="AI provider" description="Used to rewrite sentences and write summaries, from your verified facts. A posting is sent only when its job title is unclear, to name the job.">
          <Provider value={settings.llm_provider} />
        </Section>
      </>}
      <Section title="Applying" description="How Send application works. Each send can choose too, from the button's menu.">
        <Applying />
      </Section>
      <Section title="Parts" description="Re-read the resumes in reference material/ and rebuild the parts and keyword index.">
        <Data />
      </Section>
      <Section title="Keyword dictionary" description="Keywords, their category and the words that count as each one. Changes apply after a rebuild.">
        <JsonDoc docKey="keywords" label="Keyword dictionary" after="rebuild" />
      </Section>
      <Section title="Title dictionary" description="Similar job titles, grouped, with the keywords that go with each group. It recognises a posting's title, offers others for the resume, and helps choose between equally fitting sentences.">
        <JsonDoc docKey="titles" label="Title dictionary" />
      </Section>
      <Section title="Status rules" description="Guards (patterns that mark sentences as embellished and so on) and per-part status overrides.">
        <JsonDoc docKey="status_overrides" label="Status rules" after="rebuild" />
      </Section>
    </div>
  )
}
