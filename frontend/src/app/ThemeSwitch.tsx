import { Moon, Sun } from 'lucide-react'
import { setTheme, useTheme } from '@/lib/theme'

/** Between light and dark mode. */
export function ThemeSwitch({ className }: { className?: string }) {
  const dark = useTheme() === 'dark'
  const Icon = dark ? Sun : Moon
  return (
    <button type="button" onClick={() => setTheme(dark ? 'light' : 'dark')} className={className}>
      <Icon className="size-4" />{dark ? 'Light mode' : 'Dark mode'}
    </button>
  )
}
