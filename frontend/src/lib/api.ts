import { readStorage, removeStorage, writeStorage } from './storage'

export const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? 'http://localhost:8000/api/v1'
).replace(/\/$/, '')

const TOKENS_STORAGE_KEY = 'mohef.auth.tokens'

export interface StoredTokens {
  accessToken: string
  refreshToken: string
}

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export function getStoredTokens(): StoredTokens | null {
  const raw = readStorage(TOKENS_STORAGE_KEY)
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as Partial<StoredTokens>
    if (parsed.accessToken && parsed.refreshToken) {
      return { accessToken: parsed.accessToken, refreshToken: parsed.refreshToken }
    }
    return null
  } catch {
    return null
  }
}

export function setStoredTokens(tokens: StoredTokens): void {
  writeStorage(TOKENS_STORAGE_KEY, JSON.stringify(tokens))
}

export function clearStoredTokens(): void {
  removeStorage(TOKENS_STORAGE_KEY)
}

export function createIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2, 11)}`
}

type UnauthorizedHandler = () => void

let onUnauthorizedCallback: UnauthorizedHandler | null = null
let refreshInFlight: Promise<StoredTokens | null> | null = null

export function registerUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  onUnauthorizedCallback = handler
}

function extractErrorMessage(payload: unknown, fallbackStatus: number): string {
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>
    if (Array.isArray(record.detail) && record.detail.length > 0) {
      const first = record.detail[0] as Record<string, unknown> | undefined
      if (first && typeof first.msg === 'string') {
        const loc = Array.isArray(first.loc) ? first.loc.at(-1) : undefined
        return typeof loc === 'string' ? `${loc}: ${first.msg}` : first.msg
      }
    }
    if (typeof record.detail === 'string' && record.detail.trim()) {
      return record.detail
    }
    if (typeof record.message === 'string' && record.message.trim()) {
      return record.message
    }
  }
  return `Permintaan gagal (kode ${fallbackStatus})`
}

async function performRefresh(): Promise<StoredTokens | null> {
  const current = getStoredTokens()
  if (!current?.refreshToken) return null

  try {
    const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: current.refreshToken }),
    })

    if (!response.ok) {
      clearStoredTokens()
      return null
    }

    const data = (await response.json()) as {
      access_token: string
      refresh_token: string
    }
    const nextTokens: StoredTokens = {
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
    }
    setStoredTokens(nextTokens)
    return nextTokens
  } catch {
    return null
  }
}

async function refreshSessionOnce(): Promise<StoredTokens | null> {
  if (!refreshInFlight) {
    refreshInFlight = performRefresh().finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}

export interface ApiRequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  skipAuth?: boolean
  idempotencyKey?: string
}

export async function apiFetch<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { body, skipAuth = false, idempotencyKey, headers: customHeaders, ...init } = options

  const makeRequest = async (accessToken: string | null): Promise<Response> => {
    const headers = new Headers(customHeaders)
    const isFormData = typeof FormData !== 'undefined' && body instanceof FormData

    if (body !== undefined && !isFormData && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json')
    }
    if (!skipAuth && accessToken) {
      headers.set('Authorization', `Bearer ${accessToken}`)
    }
    if (idempotencyKey) {
      headers.set('Idempotency-Key', idempotencyKey)
    }

    const url = path.startsWith('http')
      ? path
      : `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`

    return fetch(url, {
      ...init,
      headers,
      body:
        body === undefined
          ? undefined
          : isFormData
            ? (body as FormData)
            : JSON.stringify(body),
    })
  }

  const stored = getStoredTokens()
  let response: Response
  try {
    response = await makeRequest(stored?.accessToken ?? null)
  } catch {
    throw new ApiError(0, 'Tidak dapat terhubung ke server. Periksa koneksi internet Anda.')
  }

  if (response.status === 401 && !skipAuth && stored?.refreshToken) {
    const refreshed = await refreshSessionOnce()
    if (refreshed) {
      try {
        response = await makeRequest(refreshed.accessToken)
      } catch {
        throw new ApiError(0, 'Tidak dapat terhubung ke server. Periksa koneksi internet Anda.')
      }
    } else {
      clearStoredTokens()
      onUnauthorizedCallback?.()
      throw new ApiError(401, 'Sesi berakhir. Silakan login kembali.')
    }
  }

  const contentType = response.headers.get('content-type') ?? ''
  const isJson = contentType.includes('application/json')
  const payload = isJson ? await response.json().catch(() => null) : await response.text().catch(() => null)

  if (!response.ok) {
    if (response.status === 401 && !skipAuth) {
      clearStoredTokens()
      onUnauthorizedCallback?.()
    }
    throw new ApiError(response.status, extractErrorMessage(payload, response.status), payload)
  }

  return payload as T
}
