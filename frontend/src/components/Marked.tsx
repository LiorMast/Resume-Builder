/** Text with every match of `pattern` wrapped in a highlighter mark. */
export function Marked({ text, pattern }: { text: string; pattern?: RegExp | null }) {
  if (!pattern || !text) return <>{text}</>
  const out: React.ReactNode[] = []
  let last = 0
  for (const m of text.matchAll(pattern)) {
    if (!m[0]) continue
    out.push(text.slice(last, m.index), <mark key={m.index} className="kw">{m[0]}</mark>)
    last = m.index + m[0].length
  }
  out.push(text.slice(last))
  return <>{out}</>
}
