// TanStack Query hooks: one per thing the pages read, plus a shared mutation for job changes.
import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from './client'
import { isActive } from '@/lib/apply'
import type { Application, ApplicationList, ApplySettings, BankField, Facets, FeedCompanies, FeedFetchStatus, FeedProfile, FeedSearch, FeedShow, FeedSort, JobSummary, JobView, Meta, Recipes, Settings, Theme, VersionSummary } from './types'

export const keys = {
  meta: ['meta'] as const,
  jobs: ['jobs'] as const,
  job: (id: number) => ['job', id] as const,
  versions: ['versions'] as const,
  settings: ['settings'] as const,
  themes: ['themes'] as const,
  feed: ['feed'] as const,
  feedProfile: ['feed', 'profile'] as const,
  feedCompanies: ['feed', 'companies'] as const,
  feedPresets: ['feed', 'presets'] as const,
  feedFetch: ['feedFetch'] as const,
  applications: ['applications'] as const,
  application: (id: number) => ['application', id] as const,
  fieldBank: ['fieldBank'] as const,
  applySettings: ['applySettings'] as const,
  recipes: ['recipes'] as const,
}

export const useMeta = () => useQuery({ queryKey: keys.meta, queryFn: () => api<Meta>('/meta') })
/** The jobs; asked again every 3 s while one of their applications is in progress, so its chip keeps up. */
export const useJobs = () =>
  useQuery({ queryKey: keys.jobs, queryFn: () => api<JobSummary[]>('/jobs'),
    refetchInterval: (q) => (q.state.data?.some((j) => j.application && isActive(j.application.status)) ? 3000 : false) })
/** A job with its resume; nothing is asked for while there is no id. */
export const useJob = (id: number | undefined) =>
  useQuery({ queryKey: keys.job(id ?? 0), queryFn: () => api<JobView>(`/jobs/${id}`), enabled: id !== undefined })
export const useVersions = (jobId?: number) =>
  useQuery({
    queryKey: jobId ? [...keys.versions, jobId] : keys.versions,
    queryFn: () => api<VersionSummary[]>(`/versions${jobId ? `?job=${jobId}` : ''}`),
  })
export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: () => api<Settings>('/settings') })

/** The resume themes, the default first. */
export const useThemes = () => useQuery({ queryKey: keys.themes, queryFn: () => api<Theme[]>('/themes') })

export interface FeedQuery { facets: Facets; show: FeedShow; sort: FeedSort; page: number }
/** The job feed from page `q.page` on: one page at first, and the next with each `fetchNextPage`. The last answer stays on
 *  screen while a new one loads. */
export const useFeedSearch = (q: FeedQuery) =>
  useInfiniteQuery({
    queryKey: [...keys.feed, 'search', q],
    queryFn: ({ pageParam }) => api<FeedSearch>('/feed/search', { json: { ...q, page: pageParam } }),
    initialPageParam: q.page,
    getNextPageParam: (last) => (last.page < last.n_pages - 1 ? last.page + 1 : undefined),
    placeholderData: keepPreviousData,
  })
export const useFeedProfile = () => useQuery({ queryKey: keys.feedProfile, queryFn: () => api<FeedProfile>('/feed/profile') })
export const useFeedCompanies = () => useQuery({ queryKey: keys.feedCompanies, queryFn: () => api<FeedCompanies>('/feed/companies') })
/** The background fetch's status, asked again every 1.5 s while it runs. */
export const useFeedFetch = () =>
  useQuery({ queryKey: keys.feedFetch, queryFn: () => api<FeedFetchStatus>('/feed/fetch'), refetchInterval: (q) => (q.state.data?.running ? 1500 : false) })
export const useFeedPresets = () => useQuery({ queryKey: keys.feedPresets, queryFn: () => api<Record<string, Facets>>('/feed/presets') })

// ---------------------------------------------------------------- auto-apply
/** Every application; asked again every 3 s while any is in progress. */
export const useApplications = () =>
  useQuery({ queryKey: keys.applications, queryFn: () => api<ApplicationList>('/applications'),
    refetchInterval: (q) => (q.state.data?.applications.some((a) => isActive(a.status)) ? 3000 : false) })
/** One application with its answers and log; asked again every 2 s while in progress or being diagnosed. */
export const useApplication = (id: number | null) =>
  useQuery({ queryKey: keys.application(id ?? 0), queryFn: () => api<Application>(`/applications/${id}`), enabled: id !== null,
    refetchInterval: (q) => (q.state.data && (isActive(q.state.data.status) || q.state.data.diagnosing) ? 2000 : false) })
export const useFieldBank = () => useQuery({ queryKey: keys.fieldBank, queryFn: () => api<{ fields: BankField[] }>('/field-bank') })
export const useApplySettings = () => useQuery({ queryKey: keys.applySettings, queryFn: () => api<ApplySettings>('/apply/settings') })
export const useRecipes = () => useQuery({ queryKey: keys.recipes, queryFn: () => api<Recipes>('/recipes') })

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
