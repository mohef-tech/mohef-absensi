import { apiFetch } from '../../lib/api'
import type { AuthTokenResponse, MeResponse } from './types'

export interface LoginPayload {
  email: string
  password: string
}

export async function loginRequest(payload: LoginPayload): Promise<AuthTokenResponse> {
  return apiFetch<AuthTokenResponse>('/auth/login', {
    method: 'POST',
    body: payload,
    skipAuth: true,
  })
}

export async function getMeRequest(): Promise<MeResponse> {
  return apiFetch<MeResponse>('/auth/me')
}

export async function logoutRequest(refreshToken: string | null): Promise<void> {
  await apiFetch<{ message: string }>('/auth/logout', {
    method: 'POST',
    body: { refresh_token: refreshToken },
  })
}
