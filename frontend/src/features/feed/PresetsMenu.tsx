import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Save } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { keys, toastError, useFeedPresets } from '@/api/hooks'
import type { Facets } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { FeedView } from './useFeedView'

/** Save the current filters under a name, and load or delete saved sets. */
export function PresetsMenu({ view }: { view: FeedView }) {
  const qc = useQueryClient()
  const { data: presets = {} } = useFeedPresets()
  const [picked, setPicked] = useState('')
  const [name, setName] = useState('')
  const done = (message: string) => (saved: Record<string, Facets>) => {
    qc.setQueryData(keys.feedPresets, saved)
    toast.success(message)
  }
  const save = useMutation({
    mutationFn: () => api<Record<string, Facets>>('/feed/presets', { method: 'PUT', json: { name, facets: view.facets } }),
    onSuccess: (saved) => { done(`Saved “${name.trim()}”`)(saved); setName('') },
    onError: toastError,
  })
  const remove = useMutation({
    mutationFn: () => api<Record<string, Facets>>(`/feed/presets?name=${encodeURIComponent(picked)}`, { method: 'DELETE' }),
    onSuccess: (saved) => { done(`Deleted “${picked}”`)(saved); setPicked('') },
    onError: toastError,
  })
  const names = Object.keys(presets)
  return (
    <div className="space-y-2">
      <p className="text-muted-foreground text-xs">Saved filters</p>
      {names.length > 0 && (
        <div className="flex gap-1.5">
          <select aria-label="Saved filters" value={picked} onChange={(e) => setPicked(e.target.value)}
            className="bg-card h-8 min-w-0 flex-1 rounded-md border px-2 text-[13px]" dir="auto">
            <option value="">Pick a saved set…</option>
            {names.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
          <Button size="sm" variant="outline" className="bg-card" disabled={!picked} onClick={() => view.setFacets(presets[picked], true)}>Load</Button>
          <Button size="sm" variant="ghost" disabled={!picked || remove.isPending} onClick={() => remove.mutate()}>Delete</Button>
        </div>
      )}
      <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); if (name.trim()) save.mutate() }}>
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Save these filters as…" aria-label="Name for these filters"
          className="bg-card h-8" dir="auto" />
        <Button type="submit" size="sm" variant="outline" className="bg-card" disabled={!name.trim() || save.isPending}><Save />Save</Button>
      </form>
    </div>
  )
}
