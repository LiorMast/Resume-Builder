import { useQueryClient } from '@tanstack/react-query'
import { Plus, Save } from 'lucide-react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { api, qs } from '@/api/client'
import { keys, useJobChange } from '@/api/hooks'
import type { JobView, Resume, Theme } from '@/api/types'
import { Button } from '@/components/ui/button'
import { DownloadButtons } from '@/features/resumes/DownloadButtons'
import { DefaultThemeButton } from '@/features/themes/DefaultThemeButton'
import { OptionsPopover } from './OptionsPopover'
import { ProfilePopover } from './ProfilePopover'
import { ThemePicker } from './ThemePicker'
import { VersionsMenu } from './VersionsMenu'

interface Props {
  view: JobView
  themes: Theme[]
  theme: Theme
  /** The resume as it shows now, and the slots in it that show their short version. */
  resume: Resume
  short: string[]
  /** Saves what is previewed on the sheet. */
  beforeDownload: () => Promise<unknown>
}

/** What can be done with the whole resume: its theme, options, more from the profile, versions and downloads. */
export function JobTools({ view, themes, theme, resume, short, beforeDownload }: Props) {
  const { job } = view
  const qc = useQueryClient()
  const change = useJobChange(job.id)
  const useTheme = (id: string) => change.mutate(() => api<JobView>(`/jobs/${job.id}`, { method: 'PATCH', json: { options: { ...view.options, theme: id } } }))
  const saveVersion = () => api(`/jobs/${job.id}/versions`, { json: { short } }).then(() => {
    toast.success('Version saved')
    qc.invalidateQueries({ queryKey: keys.versions })
    qc.invalidateQueries({ queryKey: keys.jobs })
  })
  return (
    <>
      <ThemePicker resume={resume} themes={themes} value={theme.id} onPick={useTheme} footer={<>
        <span className="mr-auto text-[13px] font-medium" dir="auto">{theme.name}</span>
        <DefaultThemeButton theme={theme} />
        <Button asChild size="sm" variant="outline" className="bg-card"><Link to={`/themes/${theme.id}?job=${job.id}`}>Edit this theme</Link></Button>
      </>} />
      <OptionsPopover view={view} />
      <ProfilePopover view={view} trigger={<Button variant="outline" size="sm" className="bg-card"><Plus />Add from profile</Button>} />
      <VersionsMenu view={view} />
      <Button variant="outline" size="sm" className="bg-card" onClick={saveVersion}><Save />Save version</Button>
      <DownloadButtons path={`/jobs/${job.id}/download`} query={qs({ short })} beforeDownload={beforeDownload} />
    </>
  )
}
