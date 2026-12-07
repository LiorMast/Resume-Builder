import { useQueryClient } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { toast } from 'sonner'
import { keys } from '@/api/hooks'
import { Button } from '@/components/ui/button'

const FORMATS = ['docx', 'pdf', 'md'] as const

/** Fetch a file and save it under the server's name; a failure throws the API's message. */
async function saveFile(href: string) {
  const res = await fetch(href)
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error ?? `Download failed (${res.status})`)
  const disposition = res.headers.get('Content-Disposition') ?? ''
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1]
  const name = encoded ? decodeURIComponent(encoded) : /filename="?([^";]+)"?/i.exec(disposition)?.[1] ?? 'resume'
  const url = URL.createObjectURL(await res.blob())
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  URL.revokeObjectURL(url)
}

interface Props {
  /** An API path that answers with a file (`?format=` is added). */
  path: string
  /** More of the query string, as `qs` makes it ("?a=1&b=2" or ""). */
  query?: string
  size?: 'sm' | 'default'
  /** Runs before the download (e.g. saving what is previewed); the download is skipped if it fails. */
  beforeDownload?: () => Promise<unknown>
}

/** .docx, .pdf and .md downloads. */
export function DownloadButtons({ path, query = '', size = 'sm', beforeDownload }: Props) {
  const qc = useQueryClient()
  // Downloading the current resume also saves it as a version.
  const refresh = () => { qc.invalidateQueries({ queryKey: keys.versions }); qc.invalidateQueries({ queryKey: keys.jobs }) }
  const click = (href: string) => async (e: React.MouseEvent) => {
    e.preventDefault()
    try { await beforeDownload?.() } catch { return }  // the failed save already showed why
    try { await saveFile(href); refresh() } catch (err) { toast.error((err as Error).message) }
  }
  return (
    <div className="flex gap-1.5">
      {FORMATS.map((f, i) => {
        const href = `/api${path}${query || '?'}${query ? '&' : ''}format=${f}`
        return (
          <Button key={f} asChild size={size} variant={i ? 'outline' : 'default'} className={i ? 'bg-card' : undefined}>
            <a href={href} download onClick={click(href)}>{!i && <Download />}.{f}</a>
          </Button>
        )
      })}
    </div>
  )
}
