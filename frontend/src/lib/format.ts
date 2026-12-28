const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' })
const dayYear = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })

/** "12 Nov" this year, "12 Nov 2025" otherwise. */
export function shortDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  return (d.getFullYear() === new Date().getFullYear() ? day : dayYear).format(d)
}

/** "14:02". */
export const clockTime = (iso: string) => time.format(new Date(iso))

export const dateTime = (iso: string) => `${shortDate(iso)}, ${clockTime(iso)}`

/** How long something has taken: "12 s", and from a minute on whole minutes, "1 min". */
export const duration = (seconds: number) => (seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min`)

export function percent(part: number, whole: number): number {
  return whole ? Math.round((100 * part) / whole) : 0
}

/** "1 job", "1,204 jobs". */
export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`
