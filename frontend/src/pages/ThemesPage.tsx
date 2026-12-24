import { Loader2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { useSettings, useThemes } from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { Pill } from '@/components/Pill'
import { ResumeThumbnail } from '@/components/ResumeThumbnail'
import { Button } from '@/components/ui/button'
import { DefaultThemeButton } from '@/features/themes/DefaultThemeButton'
import { RemoveThemeButton } from '@/features/themes/RemoveThemeButton'
import { copyName, draftOf, useSaveTheme } from '@/features/themes/themeChanges'
import { usePreviewResume } from '@/features/themes/usePreviewResume'

export function ThemesPage() {
  const { data: themes, error } = useThemes()
  const { data: settings } = useSettings()
  const resume = usePreviewResume()
  const create = useSaveTheme()
  const navigate = useNavigate()
  if (error) return <EmptyState title="The themes can't be shown">{error.message}</EmptyState>
  if (!themes || !resume) return <div className="text-muted-foreground flex items-center gap-2"><Loader2 className="size-4 animate-spin" />Loading the themes…</div>
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Themes" description="How your resumes look. Change any theme, or start a new one from the nearest." />
      <ul className="grid gap-4 md:grid-cols-2">
        {themes.map((t) => (
          <li key={t.id} className="bg-card flex gap-4 rounded-lg border p-4">
            <Link to={`/themes/${t.id}`} aria-hidden tabIndex={-1} className="shrink-0"><ResumeThumbnail resume={resume} theme={t} /></Link>
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <h2 className="font-semibold" dir="auto">{t.name}</h2>
                {settings?.generate_defaults.theme === t.id && <Pill tone="ok">Default</Pill>}
                {t.own && <Pill tone="edit">{t.built_in ? 'Edited' : 'Yours'}</Pill>}
              </div>
              <p className="text-muted-foreground text-[13px]" dir="auto">{t.description}</p>
              <div className="mt-auto flex flex-wrap gap-1.5 pt-2">
                <Button asChild size="sm"><Link to={`/themes/${t.id}`} aria-label={`Edit ${t.name}`}>Edit</Link></Button>
                <Button size="sm" variant="outline" className="bg-card" disabled={create.isPending}
                  onClick={() => create.mutate({ draft: { ...draftOf(t), name: copyName(t.name) } }, { onSuccess: (made) => navigate(`/themes/${made.id}`) })}>
                  New from this
                </Button>
                {settings?.generate_defaults.theme !== t.id && <DefaultThemeButton theme={t} />}
                <RemoveThemeButton theme={t} />
              </div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
