export type User = { id: string; username: string }
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message) }
}
export function csrf() {
  return document.cookie.split(';').map(v => v.trim()).find(v => v.startsWith('clipper_csrf='))?.slice(13) || ''
}
export async function api<T = unknown>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !(options.body instanceof FormData) && !(options.body instanceof Blob)) headers.set('Content-Type', 'application/json')
  if (options.method && !['GET', 'HEAD'].includes(options.method)) headers.set('X-CSRF-Token', csrf())
  const response = await fetch('/api/v1' + path, { ...options, headers, credentials: 'same-origin' })
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    if (response.status === 401 && path !== '/auth/login') window.dispatchEvent(new Event('auth:expired'))
    throw new ApiError(response.status, data.code || 'request_failed', data.message || '请求未完成，请重试')
  }
  return data as T
}
export function post<T = unknown>(path: string, body: unknown, options: RequestInit = {}) {
  return api<T>(path, { ...options, method: 'POST', body: JSON.stringify(body) })
}
