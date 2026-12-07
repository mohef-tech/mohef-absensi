import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  clearStoredTokens,
  getStoredTokens,
  registerUnauthorizedHandler,
  setStoredTokens,
} from '../../lib/api'
import { getMeRequest, loginRequest, logoutRequest } from './authApi'
import { AuthContext, type AuthStatus } from './authContext'
import { deriveRoleCapabilities, type MeResponse } from './types'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>(() =>
    getStoredTokens() ? 'loading' : 'unauthenticated',
  )
  const [profile, setProfile] = useState<MeResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  const clearSession = useCallback(() => {
    clearStoredTokens()
    setProfile(null)
    setStatus('unauthenticated')
  }, [])

  const refreshProfile = useCallback(async () => {
    const tokens = getStoredTokens()
    if (!tokens) {
      clearSession()
      return
    }
    try {
      const me = await getMeRequest()
      setProfile(me)
      setError(null)
      setStatus('authenticated')
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Gagal memuat profil akun.'
      setError(message)
      if (!getStoredTokens()) {
        clearSession()
      }
    }
  }, [clearSession])

  useEffect(() => {
    registerUnauthorizedHandler(clearSession)
    return () => registerUnauthorizedHandler(null)
  }, [clearSession])

  useEffect(() => {
    if (!getStoredTokens()) return
    let active = true

    getMeRequest()
      .then((me) => {
        if (!active) return
        setProfile(me)
        setError(null)
        setStatus('authenticated')
      })
      .catch((err: unknown) => {
        if (!active) return
        const message = err instanceof Error ? err.message : 'Gagal memuat profil akun.'
        setError(message)
        if (!getStoredTokens()) {
          clearSession()
        }
      })

    return () => {
      active = false
    }
  }, [clearSession])

  const login = useCallback(async (email: string, password: string) => {
    setError(null)
    const result = await loginRequest({ email: email.trim(), password })
    setStoredTokens({
      accessToken: result.access_token,
      refreshToken: result.refresh_token,
    })
    const me = await getMeRequest()
    setProfile(me)
    setStatus('authenticated')
  }, [])

  const logout = useCallback(async () => {
    const tokens = getStoredTokens()
    try {
      if (tokens?.accessToken) {
        await logoutRequest(tokens.refreshToken)
      }
    } catch {
      // Tetap bersihkan sesi lokal meskipun request logout gagal
    } finally {
      clearSession()
    }
  }, [clearSession])

  const capabilities = useMemo(
    () => deriveRoleCapabilities(profile?.user ?? null),
    [profile?.user],
  )

  const value = useMemo(
    () => ({
      status,
      profile,
      capabilities,
      error,
      login,
      logout,
      refreshProfile,
    }),
    [status, profile, capabilities, error, login, logout, refreshProfile],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
