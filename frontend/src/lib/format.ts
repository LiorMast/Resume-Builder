const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' })
const dayYear = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })

/** "12 Nov" this year, "12 Nov 2025" otherwise. */
export function shortDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  return (d.getFullYear() === new Date().getFullYear() ? day : dayYear).format(d)
}

export const dateTime = (iso: string) => `${shortDate(iso)}, ${time.format(new Date(iso))}`

export function percent(part: number, whole: number): number {
  return whole ? Math.round((100 * part) / whole) : 0
}

/** "1 job", "1,204 jobs". */
export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`
