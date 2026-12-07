import { AlertTriangle, CheckCircle2, Clock, Lock, XCircle } from 'lucide-react'

export type StatusTone = 'verified' | 'warn' | 'danger' | 'info' | 'neutral'

interface StatusBadgeProps {
  tone: StatusTone
  label: string
}

const TONE_CLASSES: Record<StatusTone, string> = {
  verified:
    'text-status-verified-ink bg-status-verified-bg border-status-verified-border',
  warn: 'text-status-warn-ink bg-status-warn-bg border-status-warn-border',
  danger: 'text-status-danger-ink bg-status-danger-bg border-status-danger-border',
  info: 'text-status-info-ink bg-status-info-bg border-status-info-border',
  neutral: 'text-status-neutral-ink bg-status-neutral-bg border-status-neutral-border',
}

function StatusIcon({ tone }: { tone: StatusTone }) {
  const iconClass = 'w-3.5 h-3.5 shrink-0'
  switch (tone) {
    case 'verified':
      return <CheckCircle2 className={iconClass} aria-hidden="true" />
    case 'warn':
      return <AlertTriangle className={iconClass} aria-hidden="true" />
    case 'danger':
      return <XCircle className={iconClass} aria-hidden="true" />
    case 'info':
      return <Clock className={iconClass} aria-hidden="true" />
    case 'neutral':
      return <Lock className={iconClass} aria-hidden="true" />
  }
}

export function StatusBadge({ tone, label }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[6px] border px-2 py-0.5 text-xs font-medium leading-5 ${TONE_CLASSES[tone]}`}
    >
      <StatusIcon tone={tone} />
      <span>{label}</span>
    </span>
  )
}
