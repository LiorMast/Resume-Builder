import { useEffect, useState } from 'react'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  value: unknown
  onChange: (value: unknown, valid: boolean) => void
  problems?: string[]
  rows?: number
  label: string
}

/** JSON in a text box `rows` lines tall that scrolls: shows parse errors as you type and hands back the parsed value
 *  when it is valid. */
export function JsonEditor({ value, onChange, problems = [], rows = 24, label }: Props) {
  const [text, setText] = useState(() => JSON.stringify(value, null, 2))
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    setText(JSON.stringify(value, null, 2))
    setError(null)
  }, [value])
  const messages = error ? [error] : problems
  return (
    <div>
      <Textarea
        aria-label={label}
        value={text}
        rows={rows}
        spellCheck={false}
        className="bg-card field-sizing-fixed font-mono text-[12.5px] leading-relaxed"
        onChange={(e) => {
          setText(e.target.value)
          try {
            const parsed = JSON.parse(e.target.value)
            setError(null)
            onChange(parsed, true)
          } catch (err) {
            setError(`Not valid JSON: ${(err as Error).message}`)
            onChange(undefined, false)
          }
        }}
      />
      {messages.length > 0 && (
        <ul className="text-bad mt-2 list-disc space-y-0.5 pl-5 text-sm">{messages.map((m) => <li key={m}>{m}</li>)}</ul>
      )}
    </div>
  )
}
