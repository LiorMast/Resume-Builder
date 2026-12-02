import { useQueryClient } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { keys } from '@/api/hooks'
import { Button } from '@/components/ui/button'

/** .docx and .md downloads for an API path that answers with a file (`?format=` is added). */
export function DownloadButtons({ path, size = 'sm' }: { path: string; size?: 'sm' | 'default' }) {
  const qc = useQueryClient()
  // Downloading the current resume also saves it as a version.
  const refresh = () => setTimeout(() => { qc.invalidateQueries({ queryKey: keys.versions }); qc.invalidateQueries({ queryKey: keys.jobs }) }, 800)
  return (
    <div className="flex gap-1.5">
      <Button asChild size={size}><a href={`/api${path}?format=docx`} download onClick={refresh}><Download />.docx</a></Button>
      <Button asChild size={size} variant="outline" className="bg-card"><a href={`/api${path}?format=md`} download onClick={refresh}>.md</a></Button>
    </div>
  )
}
