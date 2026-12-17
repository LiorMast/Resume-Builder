import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { api, ApiError } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { JobView } from '@/api/types'

export interface Posting { title: string; company: string; location: string; url: string; apply_url?: string; posting: string }

/** Start a tracked job from a posting and open its resume; a posting already tracked opens that job. */
export function useTailor() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (posting: Posting) => api<JobView>('/jobs', { json: posting }),
    onSuccess: (view) => { qc.invalidateQueries({ queryKey: keys.jobs }); navigate(`/jobs/${view.job.id}`) },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409 && typeof e.data.job_id === 'number') {
        toast('You already track this job')
        navigate(`/jobs/${e.data.job_id}`)
      } else toastError(e)
    },
  })
}
