import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { Settings, Theme } from '@/api/types'

/** What the editor changes; the rest of a theme is the app's to say. */
export type ThemeDraft = Omit<Theme, 'id' | 'built_in' | 'own'>

export const draftOf = ({ name, description, margins, first, side, css }: Theme): ThemeDraft => ({ name, description, margins, first, side, css })

/** The name of a theme made from another (names go up to 60 characters). */
export const copyName = (name: string) => `${name.slice(0, 55)} copy`

/** Save a theme's changes, or without an id, a new theme. */
export function useSaveTheme() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, draft }: { id?: string; draft: ThemeDraft }) =>
      api<Theme>(id ? `/themes/${id}` : '/themes', { method: id ? 'PUT' : 'POST', json: draft }),
    onSuccess: (saved, { id }) => {
      qc.setQueryData<Theme[]>(keys.themes, (all = []) => (id ? all.map((t) => (t.id === id ? saved : t)) : [...all, saved]))
      qc.invalidateQueries({ queryKey: keys.themes })
      toast.success(id ? `Saved ${saved.name}` : `Created ${saved.name}`)
    },
    onError: toastError,
  })
}

/** Delete a theme of yours, or put a changed built-in one back as it came. */
export function useRemoveTheme() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (theme: Theme) => api(`/themes/${theme.id}`, { method: 'DELETE' }),
    onSuccess: (_, theme) => {
      for (const queryKey of [keys.themes, keys.settings, ['job']]) qc.invalidateQueries({ queryKey })
      toast.success(theme.built_in ? `${theme.name} is as it came again` : `Deleted ${theme.name}`)
    },
    onError: toastError,
  })
}

/** Make a theme the one resumes start in. The other defaults stay as they are on the server. */
export function useSetDefaultTheme() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (theme: Theme) => {
      const { generate_defaults } = await api<Settings>('/settings')
      return api<Settings>('/settings', { method: 'PUT', json: { generate_defaults: { ...generate_defaults, theme: theme.id } } })
    },
    onSuccess: (settings, theme) => {
      qc.setQueryData(keys.settings, settings)
      qc.invalidateQueries({ queryKey: ['job'] })
      toast.success(`${theme.name} is the default theme`)
    },
    onError: toastError,
  })
}
