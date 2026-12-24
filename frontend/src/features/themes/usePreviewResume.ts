import { useJob, useJobs } from '@/api/hooks'
import type { Resume } from '@/api/types'
import { SAMPLE_RESUME } from '@/lib/sampleResume'

/** The resume themes are shown on: the given job's, else your newest job's, else a made-up one. Undefined while loading. */
export function usePreviewResume(jobId?: number): Resume | undefined {
  const jobs = useJobs()
  const job = useJob(jobId ?? jobs.data?.[0]?.id)
  if (job.data) return job.data.resume
  return (jobId === undefined && jobs.isLoading) || job.isLoading ? undefined : SAMPLE_RESUME
}
