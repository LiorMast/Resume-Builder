import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, ApiError } from '@/api/client'
import { keys, toastError } from '@/api/hooks'
import type { Obj } from '@/lib/profile'

export interface SavedProfile { version_id: number | null; data: Obj | null }
export type SaveStatus = 'saved' | 'pending' | 'saving' | 'invalid' | 'error'

const SAVE_AFTER_MS = 800

/** The profile being edited, saved on its own shortly after each change (one save at a time, the newest draft wins). */
export function useProfileDraft() {
  const qc = useQueryClient()
  const { data: saved } = useQuery({ queryKey: ['profile'], queryFn: () => api<SavedProfile>('/profile') })
  const [draft, setDraft] = useState<Obj | null>(null)
  const [status, setStatus] = useState<SaveStatus>('saved')
  const [problems, setProblems] = useState<string[]>([])
  const latest = useRef<Obj | null>(null)
  const savedJson = useRef('')
  const base = useRef<number | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const busy = useRef(false)
  const again = useRef(false)

  const load = useCallback((r: SavedProfile) => {
    qc.setQueryData(['profile'], r)
    latest.current = r.data
    savedJson.current = JSON.stringify(r.data)
    base.current = r.version_id
    setDraft(r.data)
    setProblems([])
    setStatus('saved')
  }, [qc])

  useEffect(() => {
    if (saved?.data && latest.current === null) load(saved)
  }, [saved, load])

  const reload = useCallback(() => api<SavedProfile>('/profile').then(load, toastError), [load])

  const save = useCallback(async function saveDraft(): Promise<void> {
    clearTimeout(timer.current)
    timer.current = undefined
    if (busy.current) { again.current = true; return }
    const data = latest.current
    if (!data || JSON.stringify(data) === savedJson.current) { setStatus('saved'); return }
    busy.current = true
    setStatus('saving')
    try {
      const r = await api<SavedProfile>('/profile', { method: 'PUT', json: { data, base_version_id: base.current } })
      base.current = r.version_id
      savedJson.current = JSON.stringify(data)
      qc.setQueryData(['profile'], r)
      qc.invalidateQueries({ queryKey: ['profile-versions'] })
      qc.invalidateQueries({ queryKey: keys.meta })
      qc.invalidateQueries({ queryKey: ['job'] })
      setProblems([])
      setStatus(latest.current === data ? 'saved' : 'pending')
    } catch (e) {
      if (e instanceof ApiError && e.status === 400 && Array.isArray(e.data.problems)) {
        setProblems(e.data.problems as string[])
        setStatus('invalid')
      } else {
        setStatus('error')
        if (e instanceof ApiError && e.status === 409) toast.error(e.message, { action: { label: 'Reload', onClick: reload } })
        else toastError(e as Error)
      }
    } finally {
      busy.current = false
      if (again.current || (latest.current !== data && timer.current === undefined)) { again.current = false; saveDraft() }
    }
  }, [qc, reload])

  /** Change the draft (to a value or from the newest draft) and save it shortly after. */
  const update = useCallback((next: Obj | ((d: Obj) => Obj)) => {
    if (!latest.current) return
    const value = typeof next === 'function' ? next(latest.current) : next
    latest.current = value
    setDraft(value)
    setStatus('pending')
    clearTimeout(timer.current)
    timer.current = setTimeout(save, SAVE_AFTER_MS)
  }, [save])

  /** A change you can take back from the notice it shows (deleting, adding several things at once). */
  const updateWithUndo = useCallback((next: Obj | ((d: Obj) => Obj), message: string) => {
    const before = latest.current
    update(next)
    if (before) toast.success(message, { action: { label: 'Undo', onClick: () => update(before) } })
  }, [update])

  // A change still waiting to be saved is saved when you leave the page.
  useEffect(() => () => { if (timer.current !== undefined) save() }, [save])

  return { saved, draft, status, problems, update, updateWithUndo, saveNow: save, load }
}
