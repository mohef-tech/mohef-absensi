import { useEffect, useState } from 'react'
import { Monitor, Moon, Sun } from 'lucide-react'
import {
  applyColorScheme,
  COLOR_SCHEME_STORAGE_KEY,
  getStoredColorScheme,
  getSystemColorScheme,
  setColorSchemePreference,
  type ColorSchemePreference,
  type ResolvedColorScheme,
} from '../../lib/theme'

export function ThemeSelector() {
  const [preference, setPreference] = useState<ColorSchemePreference>(() => getStoredColorScheme())
  const [systemScheme, setSystemScheme] = useState<ResolvedColorScheme>(() =>
    getSystemColorScheme(),
  )

  useEffect(() => {
    applyColorScheme(preference)
  }, [preference])

  useEffect(() => {
    if (!window.matchMedia) return
    const media = window.matchMedia('(prefers-color-scheme: dark)')

    const handleSystemChange = () => {
      const nextSystem = media.matches ? 'dark' : 'light'
      setSystemScheme(nextSystem)
      if (getStoredColorScheme() === 'system') {
        applyColorScheme('system')
      }
    }

    media.addEventListener('change', handleSystemChange)
    return () => media.removeEventListener('change', handleSystemChange)
  }, [])

  useEffect(() => {
    const handleStorage = (event: StorageEvent) => {
      if (event.key === COLOR_SCHEME_STORAGE_KEY || event.key === null) {
        const nextPref = getStoredColorScheme()
        setPreference(nextPref)
        applyColorScheme(nextPref)
      }
    }
    window.addEventListener('storage', handleStorage)
    return () => window.removeEventListener('storage', handleStorage)
  }, [])

  function handleSelect(next: ColorSchemePreference) {
    setPreference(next)
    setColorSchemePreference(next)
  }

  const options: Array<{
    value: ColorSchemePreference
    label: string
    hint: string
    Icon: typeof Monitor
  }> = [
    {
      value: 'system',
      label: 'Ikuti Sistem',
      hint: `Saat ini ${systemScheme === 'dark' ? 'Gelap' : 'Terang'}`,
      Icon: Monitor,
    },
    {
      value: 'light',
      label: 'Terang',
      hint: 'Latar kontras tinggi untuk luar ruangan',
      Icon: Sun,
    },
    {
      value: 'dark',
      label: 'Gelap',
      hint: 'Nyaman untuk shift malam',
      Icon: Moon,
    },
  ]

  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium text-ink">Tampilan Layar</legend>
      <p className="text-xs text-ink-secondary">
        Pilih tema antarmuka sesuai kondisi pencahayaan lokasi kerja Anda.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
        {options.map(({ value, label, hint, Icon }) => {
          const active = preference === value
          return (
            <button
              key={value}
              type="button"
              aria-pressed={active}
              onClick={() => handleSelect(value)}
              className={`min-h-11 rounded-lg border p-3 text-left ui-transition flex items-start gap-2.5 ${
                active
                  ? 'border-accent-amber bg-raised text-ink'
                  : 'border-border-default bg-surface text-ink-secondary hover:bg-raised'
              }`}
            >
              <Icon
                className={`w-4 h-4 shrink-0 mt-0.5 ${
                  active ? 'text-accent-amber-ink' : 'text-ink-muted'
                }`}
                aria-hidden="true"
              />
              <span className="min-w-0">
                <span className="block text-sm font-medium text-ink">{label}</span>
                <span className="block text-xs text-ink-muted mt-0.5">{hint}</span>
              </span>
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}
