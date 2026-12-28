import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import { useThemes } from '@/api/hooks'
import type { Version } from '@/api/types'
import { ResumePaper } from '@/components/ResumePaper'
import { dateTime } from '@/lib/format'
import { themeOf } from '@/lib/resume'
import { DownloadButtons } from './DownloadButtons'

/** A saved version: when it was saved, its downloads, and the sheet itself. */
export function VersionPreview({ versionId, actions }: { versionId: number; actions?: React.ReactNode }) {
  const { data: v } = useQuery({ queryKey: ['version', versionId], queryFn: () => api<Version>(`/versions/${versionId}`) })
  const { data: themes } = useThemes()
  if (!v || !themes) return null
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground text-[13px]">Saved {dateTime(v.saved_at)}{v.sent && <span className="text-ok font-medium"> · the version you sent</span>}</p>
        <div className="flex gap-2 max-md:flex-wrap">{actions}<DownloadButtons path={`/versions/${v.id}/download`} /></div>
      </div>
      <ResumePaper resume={v.resume} theme={themeOf(v.resume, themes)} className="max-md:-mx-4 max-md:rounded-none" />
    </div>
  )
}
