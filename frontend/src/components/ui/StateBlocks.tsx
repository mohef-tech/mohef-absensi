import { AlertCircle, Inbox, Loader2 } from 'lucide-react'

export function LoadingState({ message = 'Memuat data...' }: { message?: string }) {
  return (
    <div
      role="status"
      className="bg-surface border border-border-default rounded-xl p-6 flex items-center gap-3 text-sm text-ink-secondary"
    >
      <Loader2 className="w-4 h-4 animate-spin text-accent-amber-ink shrink-0" aria-hidden="true" />
      <span>{message}</span>
    </div>
  )
}

export function EmptyState({
  title,
  description,
}: {
  title: string
  description: string
}) {
  return (
    <div className="bg-surface border border-border-default rounded-xl p-6 flex items-start gap-3">
      <div className="w-9 h-9 rounded-lg bg-raised border border-border-subtle flex items-center justify-center shrink-0">
        <Inbox className="w-4 h-4 text-ink-muted" aria-hidden="true" />
      </div>
      <div>
        <h3 className="text-sm font-medium text-ink">{title}</h3>
        <p className="text-sm text-ink-secondary mt-0.5">{description}</p>
      </div>
    </div>
  )
}

export function ErrorState({
  title = 'Gagal memuat data',
  message,
  onRetry,
}: {
  title?: string
  message: string
  onRetry?: () => void
}) {
  return (
    <div
      role="alert"
      className="bg-status-danger-bg border border-status-danger-border rounded-xl p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
    >
      <div className="flex items-start gap-2.5 text-status-danger-ink">
        <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
        <div>
          <h3 className="text-sm font-medium">{title}</h3>
          <p className="text-sm mt-0.5">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="min-h-11 px-4 py-2 rounded-lg border border-status-danger-border bg-surface text-ink text-sm font-medium hover:bg-raised ui-transition shrink-0"
        >
          Coba Lagi
        </button>
      )}
    </div>
  )
}
