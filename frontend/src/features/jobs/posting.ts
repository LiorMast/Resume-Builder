import { api } from '@/api/client'
import { toastError } from '@/api/hooks'

/** Opens the job page in a window on the right half of the screen, to copy from. */
export function openBeside(url: string) {
  const w = Math.round(screen.availWidth / 2)
  window.open(url, 'job-posting', `popup,left=${screen.availWidth - w},top=0,width=${w},height=${screen.availHeight}`)
}

export const readScreenshot = async (file: File) => {
  const form = new FormData()
  form.append('image', file)
  try {
    return (await api<{ text: string }>('/postings/ocr', { form })).text
  } catch (e) {
    toastError(e as Error)
    return ''
  }
}
