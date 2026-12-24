import { Check } from 'lucide-react'
import { useSettings } from '@/api/hooks'
import type { Theme } from '@/api/types'
import { Button } from '@/components/ui/button'
import { useSetDefaultTheme } from './themeChanges'

/** Makes a theme the default, or says that it is. */
export function DefaultThemeButton({ theme }: { theme: Theme }) {
  const { data: settings } = useSettings()
  const set = useSetDefaultTheme()
  const isDefault = settings?.generate_defaults.theme === theme.id
  return (
    <Button size="sm" variant="outline" className="bg-card" disabled={!settings || isDefault || set.isPending} onClick={() => set.mutate(theme)}>
      {isDefault ? <><Check />Default theme</> : 'Set as default'}
    </Button>
  )
}
