// One fetch wrapper for the whole app: JSON in, JSON out, errors carry the API's message.

export class ApiError extends Error {
  status: number
  data: Record<string, unknown>
  constructor(message: string, status: number, data: Record<string, unknown>) {
    super(message)
    this.status = status
    this.data = data
  }
}

export async function api<T>(path: string, init: { method?: string; json?: unknown; form?: FormData } = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: init.method ?? (init.json !== undefined || init.form ? 'POST' : 'GET'),
    headers: init.json !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: init.form ?? (init.json !== undefined ? JSON.stringify(init.json) : undefined),
  })
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new ApiError(data.error ?? `Request failed (${res.status})`, res.status, data)
  return data as T
}

/** A query string from a map of values; arrays become repeated keys, empty values are left out. */
export function qs(params: Record<string, string | number | boolean | string[] | undefined>): string {
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, x))
    else if (v !== undefined && v !== '' && v !== false) sp.append(k, String(v))
  }
  const s = sp.toString()
  return s ? `?${s}` : ''
}

export const slotPath = (jobId: number, slot: string) => `/jobs/${jobId}/slots/${encodeURIComponent(slot)}`
