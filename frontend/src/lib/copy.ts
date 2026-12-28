import { toast } from 'sonner'

/** Copy text and say so. Browsers offer the clipboard only over https or on this machine; on a phone that opened the app
 *  by its network address, the older way (copying a selected field) still works. */
export async function copyText(text: string) {
  try {
    if (navigator.clipboard) await navigator.clipboard.writeText(text)
    else if (!copySelected(text)) throw new Error()
    toast.success('Copied')
  } catch {
    toast.error('This browser did not allow copying.')
  }
}

function copySelected(text: string): boolean {
  const field = Object.assign(document.createElement('textarea'), { value: text, readOnly: true })
  field.style.cssText = 'position: fixed; opacity: 0'
  const parent = document.activeElement?.closest('[role=dialog]') ?? document.body  // an open drawer keeps the focus inside
  parent.append(field)
  field.select()
  const done = document.execCommand('copy')
  field.remove()
  return done
}
