import { BRAND_CONFIG } from '../../config/brand'

interface BrandMarkProps {
  size?: number
}

export function BrandMark({ size = 32 }: BrandMarkProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-label={BRAND_CONFIG.appName}
      role="img"
      className="shrink-0"
    >
      <rect width="64" height="64" rx="14" fill="var(--bg-anchor)" />
      <rect
        x="3"
        y="3"
        width="58"
        height="58"
        rx="11"
        stroke="var(--accent-amber)"
        strokeOpacity="0.55"
        strokeWidth="2"
      />
      <path
        d="M16 46V18H23L32 31L41 18H48V46H42V28L33.8 39.5H30.2L22 28V46H16Z"
        fill="var(--text-on-anchor)"
      />
      <rect x="27" y="42" width="10" height="4" rx="1.5" fill="var(--accent-amber)" />
    </svg>
  )
}
