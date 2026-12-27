import { useEffect, useRef } from 'react'
import { api } from '@/api/client'
import { useJobChange } from '@/api/hooks'
import type { JobView } from '@/api/types'

/** Has the AI name the resume when the posting's title is unclear, once per title each time the job is opened. The
 *  resume shows the default until the answer comes. True while it is asked. */
export function useTitleGuess({ job, guess_title }: JobView) {
  const { mutate, isPending } = useJobChange(job.id)
  const asked = useRef<string>(null)
  useEffect(() => {
    if (!guess_title || asked.current === job.title) return
    asked.current = job.title
    mutate(() => api<JobView>(`/jobs/${job.id}/title`, { json: {} }))
  }, [job.id, job.title, guess_title, mutate])
  return isPending
}
