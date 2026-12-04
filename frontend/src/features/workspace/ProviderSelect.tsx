import { useSettings } from '@/api/hooks'
import { PROVIDER_LABELS, PROVIDERS } from '@/lib/labels'

/** Which AI provider a rewrite uses; '' means the default from Settings. */
export function ProviderSelect({ value, onChange }: { value: string; onChange: (p: string) => void }) {
  const { data: settings } = useSettings()
  return (
    <select aria-label="AI provider" value={value || settings?.llm_provider || 'gemini'} onChange={(e) => onChange(e.target.value)}
      className="bg-card h-8 rounded-md border px-1.5 text-[13px]">
      {PROVIDERS.map((p) => <option key={p} value={p}>{PROVIDER_LABELS[p]}</option>)}
    </select>
  )
}
