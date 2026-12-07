import { readStorage, removeStorage, writeStorage } from './storage'

export type ColorSchemePreference = 'system' | 'light' | 'dark'
export type ResolvedColorScheme = 'light' | 'dark'

export const COLOR_SCHEME_STORAGE_KEY = 'mohef.color-scheme'

const THEME_COLOR_BY_SCHEME: Record<ResolvedColorScheme, string> = {
  light: '#0F172A',
  dark: '#090E1A',
}

export function getSystemColorScheme(): ResolvedColorScheme {
  if (typeof window === 'undefined' || !window.matchMedia) {
    return 'light'
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function getStoredColorScheme(): ColorSchemePreference {
  const saved = readStorage(COLOR_SCHEME_STORAGE_KEY)
  if (saved === 'light' || saved === 'dark') {
    return saved
  }
  return 'system'
}

export function resolveColorScheme(pref: ColorSchemePreference): ResolvedColorScheme {
  if (pref === 'light' || pref === 'dark') {
    return pref
  }
  return getSystemColorScheme()
}

export function applyColorScheme(pref: ColorSchemePreference): ResolvedColorScheme {
  const resolved = resolveColorScheme(pref)

  if (typeof document !== 'undefined') {
    const metaScheme = document.querySelector('meta[name="color-scheme"]')
    if (metaScheme) {
      metaScheme.setAttribute('content', pref === 'system' ? 'light dark' : pref)
    }

    const metaTheme = document.querySelector('meta[name="theme-color"]')
    if (metaTheme) {
      metaTheme.setAttribute('content', THEME_COLOR_BY_SCHEME[resolved])
    }
  }

  return resolved
}

export function setColorSchemePreference(pref: ColorSchemePreference): ResolvedColorScheme {
  if (pref === 'system') {
    removeStorage(COLOR_SCHEME_STORAGE_KEY)
  } else {
    writeStorage(COLOR_SCHEME_STORAGE_KEY, pref)
  }
  return applyColorScheme(pref)
}
