import { useId, useState, type FormEvent } from 'react'
import { AlertCircle, Eye, EyeOff, Lock, Mail } from 'lucide-react'
import { BrandMark } from '../../components/ui/BrandMark'
import { BRAND_CONFIG } from '../../config/brand'
import { ApiError } from '../../lib/api'
import { useAuth } from './authContext'

export function LoginView() {
  const { login } = useAuth()
  const emailId = useId()
  const passwordId = useId()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!email.trim() || !password) {
      setErrorMessage('Masukkan email dan password akun Anda.')
      return
    }

    setSubmitting(true)
    setErrorMessage(null)
    try {
      await login(email, password)
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.message)
      } else {
        setErrorMessage('Terjadi kendala saat menghubungi server.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-dvh bg-page flex flex-col justify-center px-4 py-8">
      <div className="w-full max-w-md mx-auto">
        <div className="bg-anchor text-on-anchor rounded-t-xl px-6 py-5 border border-b-0 border-border-default flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <BrandMark size={36} />
            <div>
              <h1 className="text-lg font-semibold tracking-tight leading-tight">
                {BRAND_CONFIG.appName}
              </h1>
              <p className="text-xs text-on-anchor-muted">{BRAND_CONFIG.tagline}</p>
            </div>
          </div>
          <span className="font-mono text-xs text-accent-amber border border-accent-amber/40 rounded-md px-2 py-1">
            PWA V1
          </span>
        </div>

        <main className="bg-surface border border-border-default rounded-b-xl p-6">
          <div className="mb-5">
            <h2 className="text-base font-semibold text-ink">Masuk ke akun kerja</h2>
            <p className="text-sm text-ink-secondary mt-1">
              Gunakan email dan password yang didaftarkan oleh admin perusahaan Anda.
            </p>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2.5 rounded-lg border border-status-danger-border bg-status-danger-bg px-3.5 py-2.5 text-sm text-status-danger-ink"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{errorMessage}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div>
              <label htmlFor={emailId} className="block text-sm font-medium text-ink mb-1.5">
                Email
              </label>
              <div className="relative">
                <Mail
                  className="w-4 h-4 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id={emailId}
                  type="email"
                  name="email"
                  autoComplete="username"
                  spellCheck={false}
                  enterKeyHint="next"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="nama@perusahaan.co.id"
                  className="w-full min-h-11 rounded-lg border border-border-default bg-surface pl-9 pr-3 py-2 text-ink placeholder:text-ink-muted ui-transition"
                />
              </div>
            </div>

            <div>
              <label htmlFor={passwordId} className="block text-sm font-medium text-ink mb-1.5">
                Password
              </label>
              <div className="relative">
                <Lock
                  className="w-4 h-4 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id={passwordId}
                  type={showPassword ? 'text' : 'password'}
                  name="password"
                  autoComplete="current-password"
                  enterKeyHint="done"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Masukkan password"
                  className="w-full min-h-11 rounded-lg border border-border-default bg-surface pl-9 pr-12 py-2 text-ink placeholder:text-ink-muted ui-transition"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Sembunyikan password' : 'Tampilkan password'}
                  aria-pressed={showPassword}
                  className="w-11 h-11 absolute right-0 top-1/2 -translate-y-1/2 flex items-center justify-center text-ink-muted hover:text-ink rounded-r-lg ui-transition"
                >
                  {showPassword ? (
                    <EyeOff className="w-4 h-4" aria-hidden="true" />
                  ) : (
                    <Eye className="w-4 h-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full min-h-11 rounded-lg bg-action-primary hover:bg-action-primary-hover text-action-primary-ink font-medium text-sm px-4 py-2.5 ui-transition disabled:opacity-60"
            >
              {submitting ? 'Memproses login...' : 'Masuk'}
            </button>
          </form>

          <p className="mt-4 pt-4 border-t border-border-subtle text-xs text-ink-muted">
            Lupa password atau akun belum aktif? Fitur reset password mandiri dan bantuan admin
            tersedia pada tahap autentikasi lengkap berikutnya.
          </p>
        </main>
      </div>
    </div>
  )
}
