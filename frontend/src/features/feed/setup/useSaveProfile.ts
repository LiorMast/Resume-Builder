import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { FeedProfile } from '@/api/types'

/** Save the search profile; the saved (cleaned) profile replaces the cached one and the feed reloads. */
export function useSaveProfile(message: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (profile: FeedProfile) => api<FeedProfile>('/feed/profile', { method: 'PUT', json: profile }),
    onSuccess: (saved) => {
      qc.setQueryData(keys.feedProfile, saved)
      qc.invalidateQueries({ queryKey: [...keys.feed, 'search'] })
      toast.success(message)
    },
    onError: toastError,
  })
}
