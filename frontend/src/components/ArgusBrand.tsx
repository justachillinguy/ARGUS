import { clsx } from 'clsx'

export const STARTUP_MOTION_KEY = 'argus_startup_motion'

export function startupMotionEnabled() {
  try { return localStorage.getItem(STARTUP_MOTION_KEY) !== 'off' } catch { return true }
}

type EyeMarkProps = {
  size?: number
  className?: string
  animated?: boolean
}

export function ArgusEyeMark({ size = 32, className, animated = false }: EyeMarkProps) {
  return (
    <span className={clsx('argus-eye-frame', animated && 'argus-eye-pulse', className)} style={{ width: size, height: size }}>
      <img
        src="/argus-mark.svg"
        width={size}
        height={size}
        alt=""
        aria-hidden="true"
        className="argus-eye-img"
      />
    </span>
  )
}

type LogoLockupProps = {
  compact?: boolean
  size?: 'sm' | 'md' | 'lg'
  subtitle?: string
  className?: string
}

export function ArgusLogoLockup({ compact = false, size = 'md', subtitle = 'INTELLIGENCE PLATFORM', className }: LogoLockupProps) {
  const markSize = size === 'sm' ? 24 : size === 'lg' ? 42 : 34
  return (
    <div className={clsx('argus-lockup', `argus-lockup-${size}`, compact && 'argus-lockup-compact', className)}>
      <ArgusEyeMark size={markSize} />
      {!compact && (
        <div className="argus-lockup-text">
          <strong className="argus-wordmark">ARGUS</strong>
          {subtitle && <span className="argus-subtitle">{subtitle}</span>}
        </div>
      )}
    </div>
  )
}

export function ArgusBootScreen({ label = 'INITIALIZING ARGUS' }: { label?: string }) {
  const animated = startupMotionEnabled()
  return (
    <div className="boot-screen" role="status" aria-live="polite">
      <div className="boot-emblem">
        {animated && <div className="boot-orbit" aria-hidden="true" />}
        <ArgusEyeMark size={58} animated={animated} />
      </div>
      <div className="boot-wordmark">ARGUS</div>
      <span className="boot-label">{label}</span>
      {animated && <div className="boot-line" aria-hidden="true" />}
    </div>
  )
}
