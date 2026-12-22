import type { FileLocation } from './types'

/** An ephemeral launcher secret lives only for the lifetime of this browser tab. */
const supplied = new URLSearchParams(location.hash.slice(1)).get('session')
if (supplied) {
  sessionStorage.setItem('matcsg-session', supplied)
  history.replaceState(null, '', location.pathname)
}
const token = sessionStorage.getItem('matcsg-session') ?? ''
export const newId = () => crypto.randomUUID().replaceAll('-', '')

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly sshError?: string) { super(message) }
}

async function request(path: string, body?: unknown, method?: string) {
  const response = await fetch('/api/v1' + path, {
    method: method ?? (body === undefined ? 'GET' : 'POST'),
    headers: { 'X-Matcsg-Session': token, 'X-Matcsg-CSRF': '1', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    redirect: 'error',
    keepalive: body !== undefined && path.endsWith('/view'),
  })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new ApiError(data.detail || `HTTP ${response.status}`, response.status, data.ssh_error)
  }
  return response
}

export async function api<T = unknown>(path: string, body?: unknown, method?: string): Promise<T> {
  return (await request(path, body, method)).json()
}

export function download(data: Blob, name: string) {
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(data)
  anchor.download = name
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 10000)
}

/** Stream large files to a chosen destination when the browser exposes its save dialog. */
export async function downloadFile(id: string, file: FileLocation, name: string, size: number) {
  const browser = window as Window & {
    showSaveFilePicker?: (options: { suggestedName: string }) => Promise<FileSystemFileHandle>
  }
  const target = size > 32 * 1024 ** 2 && browser.showSaveFilePicker
    ? await browser.showSaveFilePicker({ suggestedName: name }) : undefined
  const response = await request(`/experiments/${id}/files/download`, file)
  if (target && response.body) {
    await response.body.pipeTo(await target.createWritable())
  } else {
    download(await response.blob(), name)
  }
}

export async function exportResults(id: string, options: unknown) {
  const response = await request(`/experiments/${id}/export`, options)
  download(await response.blob(), `matcsg-${id.slice(0, 8)}.zip`)
}

export async function exportUsage(id: string, offline: boolean) {
  const response = await request(`/experiments/${id}/resources/summary?format=csv&cache_only=${offline}`)
  download(await response.blob(), `matcsg-resources-${id.slice(0, 8)}.csv`)
}

export function query(fields: Record<string, string | number | null | undefined>) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  }
  return '?' + params
}
