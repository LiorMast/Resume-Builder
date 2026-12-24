import type { Theme } from '@/api/types'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { useRemoveTheme } from './themeChanges'

/** Deletes a theme of yours, or resets a built-in one you changed. Nothing for a built-in one as it came. */
export function RemoveThemeButton({ theme, onRemoved }: { theme: Theme; onRemoved?: () => void }) {
  const remove = useRemoveTheme()
  if (!theme.own) return null
  const word = theme.built_in ? 'Reset' : 'Delete'
  return (
    <ConfirmDialog destructive title={`${word} ${theme.name}?`} confirm={`${word} theme`}
      description={theme.built_in
        ? 'Your changes to it are deleted and it looks as it came. Jobs and saved resumes in this theme change with it.'
        : 'This can’t be undone. Jobs and saved resumes in this theme will show in Classic.'}
      onConfirm={() => remove.mutate(theme, { onSuccess: onRemoved })}
      trigger={<Button size="sm" variant="ghost" className="text-bad" disabled={remove.isPending}>{word}</Button>} />
  )
}
