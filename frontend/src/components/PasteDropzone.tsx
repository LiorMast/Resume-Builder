import { ImagePlus, Loader2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { usePhone } from '@/lib/usePhone'
import { cn } from '@/lib/utils'

interface Props {
  value: string
  onChange: (value: string) => void
  /** Turns a pasted or dropped image into text (OCR); the text goes in at the cursor. */
  readImage: (file: File) => Promise<string>
  placeholder: string
  rows?: number
  autoFocus?: boolean
}

/** A text box that also takes screenshots: Ctrl+V an image or drag one in; on a phone, choose one or take a photo. */
export function PasteDropzone({ value, onChange, readImage, placeholder, rows = 10, autoFocus }: Props) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const phone = usePhone()
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)

  async function take(file: File) {
    const at = ref.current?.selectionStart ?? value.length
    setBusy(true)
    try {
      const text = await readImage(file)
      if (text) {
        const before = value.slice(0, at)
        const sep = before && !before.endsWith('\n') ? '\n' : ''
        onChange(before + sep + text + '\n' + value.slice(at))
      }
    } finally {
      setBusy(false)
    }
  }

  const imageFrom = (items: DataTransferItemList | FileList) =>
    Array.from(items as ArrayLike<DataTransferItem | File>)
      .map((x) => ('getAsFile' in x ? (x.kind === 'file' ? x.getAsFile() : null) : x))
      .find((f): f is File => !!f && f.type.startsWith('image/'))

  return (
    <div className={cn('relative rounded-lg border-2 border-dashed transition-colors', over ? 'border-primary bg-primary/5' : 'border-input')}>
      <textarea
        ref={ref}
        value={value}
        rows={rows}
        autoFocus={autoFocus}
        dir="auto"
        aria-label={placeholder}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        onPaste={(e) => {
          const img = imageFrom(e.clipboardData.items)
          if (img) { e.preventDefault(); take(img) }
        }}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          setOver(false)
          const img = imageFrom(e.dataTransfer.files)
          if (img) { e.preventDefault(); take(img) }
        }}
        className="placeholder:text-muted-foreground block w-full resize-y bg-transparent p-3 text-sm leading-relaxed outline-none max-md:text-base"
      />
      <div className="text-muted-foreground flex items-center gap-1.5 border-t border-dashed px-3 py-1.5 text-xs">
        {busy ? <><Loader2 className="size-3.5 animate-spin" />Reading the screenshot…</> :
          phone ? (
            <label className="text-foreground flex min-h-8 w-full items-center gap-2 text-[13px]">
              <ImagePlus className="size-4" />Choose a screenshot
              <input type="file" accept="image/*" className="sr-only" onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; if (file) take(file) }} />
            </label>
          ) : <><ImagePlus className="size-3.5" />Screenshots work too: paste one (Ctrl+V) or drag it here.</>}
      </div>
    </div>
  )
}
