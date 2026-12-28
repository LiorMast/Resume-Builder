import { useMutation } from '@tanstack/react-query'
import { Loader2, Scissors, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { api, slotPath } from '@/api/client'
import { toastError, useSettings } from '@/api/hooks'
import type { Candidate } from '@/api/types'
import { PartCard } from '@/components/PartCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ProviderSelect } from './ProviderSelect'

interface Props {
  jobId: number
  slot: string
  label: string
  text: string
  isSummary: boolean
  onTake: (c: Candidate) => void
}

/** AI rewrites of one summary or bullet: three versions, a shorter one, or a fresh summary. */
export function EditAiTab({ jobId, slot, label, text, isSummary, onTake }: Props) {
  const [instruction, setInstruction] = useState('')
  const [provider, setProvider] = useState('')
  const { data: settings } = useSettings()
  const using = () => provider || settings?.llm_provider

  const rewrite = useMutation({
    mutationFn: ({ shorten = false }: { shorten?: boolean }) => api<{ variants: Candidate[] }>(`${slotPath(jobId, slot)}/rewrite`, {
      json: { label, text, instruction, shorten, provider: using() },
    }),
    onError: toastError,
  })
  const fresh = useMutation({
    mutationFn: () => api<Candidate>(`/jobs/${jobId}/summary/write`, { json: { provider: using() } }),
    onSuccess: onTake,
    onError: toastError,
  })

  return (
    <div className="space-y-3">
      <div className="flex gap-1.5 max-md:flex-col">
        <Input value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="Optional: shorter, lead with Python…" className="bg-card h-8" />
        <ProviderSelect value={provider} onChange={setProvider} />
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Button size="sm" variant="outline" className="bg-card" disabled={rewrite.isPending || !text.trim()} onClick={() => rewrite.mutate({})}>
          {rewrite.isPending && !rewrite.variables?.shorten ? <Loader2 className="animate-spin" /> : <Sparkles />}Write 3 versions
        </Button>
        <Button size="sm" variant="outline" className="bg-card" disabled={rewrite.isPending || !text.trim()} onClick={() => rewrite.mutate({ shorten: true })}>
          {rewrite.isPending && rewrite.variables?.shorten ? <Loader2 className="animate-spin" /> : <Scissors />}Shorten
        </Button>
        {isSummary && (
          <Button size="sm" variant="outline" className="bg-card" disabled={fresh.isPending} onClick={() => fresh.mutate()}>
            {fresh.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}Write a fresh summary
          </Button>
        )}
      </div>
      <p className="text-muted-foreground text-xs">Sends this text, the verified facts of this {isSummary ? 'profile' : 'entry'} and the posting's keyword names. Never the posting or your contact details.</p>
      {rewrite.data?.variants.map((c, i) => <PartCard key={i} {...c} action={<Button size="xs" variant="outline" onClick={() => onTake(c)}>Use</Button>} />)}
    </div>
  )
}
