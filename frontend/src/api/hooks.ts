// TanStack Query hooks: one per thing the pages read, plus a shared mutation for job changes.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from './client'
import type { Facets, FeedCompanies, FeedFetchStatus, FeedProfile, FeedSearch, FeedShow, FeedSort, JobSummary, JobView, Meta, Settings, VersionSummary } from './types'

export const keys = {
  meta: ['meta'] as const,
  jobs: ['jobs'] as const,
  job: (id: number) => ['job', id] as const,
  versions: ['versions'] as const,
  settings: ['settings'] as const,
  feed: ['feed'] as const,
  feedProfile: ['feed', 'profile'] as const,
  feedCompanies: ['feed', 'companies'] as const,
  feedPresets: ['feed', 'presets'] as const,
  feedFetch: ['feedFetch'] as const,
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

export interface FeedQuery { facets: Facets; show: FeedShow; sort: FeedSort; page: number }
/** One page of the job feed; the last answer stays on screen while the next one loads. */
export const useFeedSearch = (q: FeedQuery) =>
  useQuery({ queryKey: [...keys.feed, 'search', q], queryFn: () => api<FeedSearch>('/feed/search', { json: q }), placeholderData: keepPreviousData })
export const useFeedProfile = () => useQuery({ queryKey: keys.feedProfile, queryFn: () => api<FeedProfile>('/feed/profile') })
export const useFeedCompanies = () => useQuery({ queryKey: keys.feedCompanies, queryFn: () => api<FeedCompanies>('/feed/companies') })
/** The background fetch's status, asked again every 1.5 s while it runs. */
export const useFeedFetch = () =>
  useQuery({ queryKey: keys.feedFetch, queryFn: () => api<FeedFetchStatus>('/feed/fetch'), refetchInterval: (q) => (q.state.data?.running ? 1500 : false) })
export const useFeedPresets = () => useQuery({ queryKey: keys.feedPresets, queryFn: () => api<Record<string, Facets>>('/feed/presets') })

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
