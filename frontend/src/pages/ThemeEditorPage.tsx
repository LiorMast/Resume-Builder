import { ArrowLeft, Loader2, Palette } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useThemes } from '@/api/hooks'
import type { Theme } from '@/api/types'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { PhoneActionBar } from '@/components/PhoneActionBar'
import { Button } from '@/components/ui/button'
import { Drawer } from '@/components/ui/drawer'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { DefaultThemeButton } from '@/features/themes/DefaultThemeButton'
import { PagePreview } from '@/features/themes/PagePreview'
import { RemoveThemeButton } from '@/features/themes/RemoveThemeButton'
import { copyName, draftOf, type ThemeDraft, useSaveTheme } from '@/features/themes/themeChanges'
import { ThemeDesign } from '@/features/themes/ThemeDesign'
import { usePreviewResume } from '@/features/themes/usePreviewResume'
import { isBalanced } from '@/lib/themeCss'
import { usePhone } from '@/lib/usePhone'
import { useUnsavedGuard } from '@/lib/useUnsavedGuard'

export function ThemeEditorPage() {
  const { id } = useParams()
  const { data: themes, error } = useThemes()
  const theme = themes?.find((t) => t.id === id)
  if (theme) return <Editor key={theme.id} theme={theme} />
  if (!themes && !error) return <div className="text-muted-foreground flex items-center gap-2"><Loader2 className="size-4 animate-spin" />Loading the theme…</div>
  return <EmptyState title="There is no such theme" action={<Button asChild><Link to="/themes">All themes</Link></Button>}>{error?.message}</EmptyState>
}

/** Change a theme with controls or in its CSS, seeing it on a resume; `?job=` is the job it was opened from. */
function Editor({ theme }: { theme: Theme }) {
  const jobId = Number(useSearchParams()[0].get('job')) || undefined
  const resume = usePreviewResume(jobId)
  const navigate = useNavigate()
  const save = useSaveTheme()
  const phone = usePhone()
  const [designing, setDesigning] = useState(false)  // on a phone: the controls are open
  const [draft, setDraft] = useState<ThemeDraft>(() => draftOf(theme))
  const [goodCss, setGoodCss] = useState(theme.css)  // half-typed CSS could style the whole app, so it isn't drawn
  const done = useRef(false)  // the changes went where they were meant to; leaving is fine

  const change = (patch: Partial<ThemeDraft>) => {
    setDraft((d) => ({ ...d, ...patch }))
    if (patch.css !== undefined && isBalanced(patch.css)) setGoodCss(patch.css)
  }
  const unsaved = JSON.stringify(draft) !== JSON.stringify(draftOf(theme))
  useUnsavedGuard(() => unsaved && !done.current)
  const leaveTo = (path: string) => { done.current = true; navigate(path) }

  const balanced = isBalanced(draft.css)
  const ready = balanced && !!draft.name.trim() && !save.isPending
  const saveAsNew = () => save.mutate({ draft: { ...draft, name: draft.name === theme.name ? copyName(draft.name) : draft.name } },
    { onSuccess: (made) => leaveTo(`/themes/${made.id}${jobId ? `?job=${jobId}` : ''}`) })

  const back = jobId ? `/jobs/${jobId}` : '/themes'
  const header = (
    <PageHeader back={back} title={<span dir="auto">{theme.name}</span>}
      description="Jobs and saved resumes in this theme change with it. To leave them as they are, save your changes as a new theme."
      more={<>
        <RemoveThemeButton theme={theme} onRemoved={() => leaveTo('/themes')} />
        <DefaultThemeButton theme={theme} />
        <Button size="sm" variant="outline" className="bg-card" disabled={!ready} onClick={saveAsNew}>Save as new theme</Button>
      </>}
      actions={<Button size="sm" disabled={!ready || !unsaved} onClick={() => save.mutate({ id: theme.id, draft })}>Save</Button>} />
  )
  const controls = (
    <Tabs defaultValue="design" className="lg:sticky lg:top-4 lg:max-h-[calc(100svh-2rem)] lg:-ml-1 lg:overflow-y-auto lg:pr-2 lg:pl-1">
      <TabsList className="w-full">
        <TabsTrigger value="design">Design</TabsTrigger>
        <TabsTrigger value="css">CSS</TabsTrigger>
      </TabsList>
      <TabsContent value="design" className="pt-3"><ThemeDesign draft={draft} onChange={change} /></TabsContent>
      <TabsContent value="css" className="space-y-2 pt-3">
        <Textarea aria-label="CSS" value={draft.css} spellCheck={false} dir="ltr" onChange={(e) => change({ css: e.target.value })}
          className="bg-card field-sizing-fixed h-[calc(100svh-17rem)] min-h-64 font-mono text-xs leading-relaxed md:text-xs" />
        {!balanced && <p className="text-bad text-[13px]">A brace {'{ or }'} is missing its pair. The page shows the last CSS that was whole.</p>}
        <p className="text-muted-foreground text-xs">What stands above the first rule is what the Design tab changes. themes/README.md lists the parts of the page you can style.</p>
      </TabsContent>
    </Tabs>
  )
  const preview = resume && <PagePreview resume={resume} theme={{ ...theme, ...draft, css: goodCss }} />

  // On a phone the page is what you see, and the controls come up below it.
  if (phone) {
    return (
      <div className={designing ? 'pb-[60svh]' : 'pb-14'}>
        {header}
        {preview}
        <PhoneActionBar><Button className="flex-1" onClick={() => setDesigning(true)}><Palette />Change this theme</Button></PhoneActionBar>
        <Drawer beside open={designing} onOpenChange={setDesigning} title="Change this theme">{controls}</Drawer>
      </div>
    )
  }
  return (
    <div className="mx-auto max-w-[1320px]">
      <Link to={back} className="text-muted-foreground hover:text-foreground mb-2 inline-flex items-center gap-1 text-[13px]">
        <ArrowLeft className="size-3.5" />{jobId ? 'Back to the job' : 'All themes'}
      </Link>
      {header}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[360px_minmax(0,1fr)]">
        {controls}
        {preview}
      </div>
    </div>
  )
}
