// TanStack Query hooks: one per thing the pages read, plus a shared mutation for job changes.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from './client'
import type { JobSummary, JobView, Meta, Settings, VersionSummary } from './types'

export const keys = {
  meta: ['meta'] as const,
  jobs: ['jobs'] as const,
  job: (id: number) => ['job', id] as const,
  versions: ['versions'] as const,
  settings: ['settings'] as const,
}

export const useMeta = () => useQuery({ queryKey: keys.meta, queryFn: () => api<Meta>('/meta') })
export const useJobs = () => useQuery({ queryKey: keys.jobs, queryFn: () => api<JobSummary[]>('/jobs') })
export const useJob = (id: number) => useQuery({ queryKey: keys.job(id), queryFn: () => api<JobView>(`/jobs/${id}`) })
export const useVersions = (jobId?: number) =>
  useQuery({
    queryKey: jobId ? [...keys.versions, jobId] : keys.versions,
    queryFn: () => api<VersionSummary[]>(`/versions${jobId ? `?job=${jobId}` : ''}`),
  })
export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: () => api<Settings>('/settings') })

/** Show an error from any mutation as a toast. */
export const toastError = (e: Error) => toast.error(e.message)

/** Run a call that answers with the job's new view; the view replaces the cached one. */
export function useJobChange(jobId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (call: () => Promise<JobView>) => call(),
    onSuccess: (view) => {
      qc.setQueryData(keys.job(jobId), view)
      qc.invalidateQueries({ queryKey: keys.jobs })
      qc.invalidateQueries({ queryKey: keys.versions })
    },
    onError: toastError,
  })
}
