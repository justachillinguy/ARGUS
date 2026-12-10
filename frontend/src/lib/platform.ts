export type PlatformKind = 'web' | 'android' | 'windows'
export type OperatingMode = 'local' | 'server'

export type ServerConfig = {
  mode: OperatingMode
  serverUrl: string
  allowInsecureLan: boolean
}

export type LocalBackendInfo = {
  baseUrl: string
  port: number
  dataDir: string
  status: string
}

const SERVER_CONFIG_KEY = 'argus_server_config_v1'
let activeLocalBaseUrl = ''
let csrfTokenMemory = ''

export function isTauriRuntime(): boolean {
  return typeof window !== 'undefined' && Boolean((window as any).__TAURI_INTERNALS__?.invoke)
}

export function isCapacitorNative(): boolean {
  if (typeof window === 'undefined') return false
  const cap = (window as any).Capacitor
  if (!cap) return false
  if (typeof cap.isNativePlatform === 'function') return Boolean(cap.isNativePlatform())
  return cap.getPlatform?.() === 'android' || cap.getPlatform?.() === 'ios'
}

export function getPlatformKind(): PlatformKind {
  if (isTauriRuntime()) return 'windows'
  if (isCapacitorNative()) return 'android'
  return 'web'
}

export async function tauriInvoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const invoke = (window as any).__TAURI_INTERNALS__?.invoke
  if (typeof invoke !== 'function') {
    throw new Error('Desktop IPC runtime is unavailable')
  }
  return invoke(cmd, args) as Promise<T>
}

export function isLoopbackHost(hostname: string): boolean {
  const h = hostname.toLowerCase().replace(/^\[|\]$/g, '')
  return h === 'localhost' || h === '127.0.0.1' || h === '::1' || h === '10.0.2.2'
}

export function validateServerUrl(raw: string, allowInsecureLan = false): { valid: boolean; normalized: string; error?: string } {
  const trimmed = raw.trim().replace(/\/+$/, '')
  if (!trimmed) {
    return { valid: false, normalized: '', error: 'Enter a server URL (e.g. https://argus.example.org)' }
  }
  let parsed: URL
  try {
    parsed = new URL(trimmed)
  } catch {
    return { valid: false, normalized: '', error: 'Invalid URL format. Include https:// or http://' }
  }
  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
    return { valid: false, normalized: '', error: 'Only HTTPS (or loopback HTTP) URLs are supported' }
  }
  if (parsed.username || parsed.password) {
    return { valid: false, normalized: '', error: 'Do not embed credentials inside the server URL' }
  }
  if (parsed.protocol === 'http:' && !isLoopbackHost(parsed.hostname) && !allowInsecureLan) {
    return {
      valid: false,
      normalized: '',
      error: 'Remote ARGUS servers require HTTPS. Enable "Allow LAN HTTP (dev only)" only on a trusted local network.',
    }
  }
  return { valid: true, normalized: `${parsed.origin}${parsed.pathname === '/' ? '' : parsed.pathname}` }
}

export function getServerConfig(): ServerConfig {
  const platform = getPlatformKind()
  const defaultMode: OperatingMode = 'local'
  const defaultUrl = platform === 'android' ? 'http://127.0.0.1:8000' : ''
  try {
    const raw = localStorage.getItem(SERVER_CONFIG_KEY)
    if (!raw) return { mode: defaultMode, serverUrl: defaultUrl, allowInsecureLan: false }
    const parsed = JSON.parse(raw)
    return {
      mode: parsed?.mode === 'server' ? 'server' : 'local',
      serverUrl: typeof parsed?.serverUrl === 'string' ? parsed.serverUrl : defaultUrl,
      allowInsecureLan: Boolean(parsed?.allowInsecureLan),
    }
  } catch {
    return { mode: defaultMode, serverUrl: defaultUrl, allowInsecureLan: false }
  }
}

export function setServerConfig(next: ServerConfig): void {
  try {
    localStorage.setItem(SERVER_CONFIG_KEY, JSON.stringify(next))
  } catch {
    // Ignore storage quota errors in restricted sandboxes
  }
}

export function setActiveLocalBaseUrl(url: string): void {
  activeLocalBaseUrl = url.replace(/\/+$/, '')
}

export function getApiBase(): string {
  const cfg = getServerConfig()
  const platform = getPlatformKind()
  if (cfg.mode === 'server' && cfg.serverUrl) {
    return cfg.serverUrl.replace(/\/+$/, '')
  }
  if (platform === 'windows') {
    return activeLocalBaseUrl || 'http://127.0.0.1:8000'
  }
  if (platform === 'android') {
    return (cfg.serverUrl || 'http://127.0.0.1:8000').replace(/\/+$/, '')
  }
  return (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '')
}

export async function ensureDesktopLocalBackend(): Promise<LocalBackendInfo | null> {
  if (!isTauriRuntime()) return null
  const info = await tauriInvoke<LocalBackendInfo>('ensure_local_backend')
  if (info?.baseUrl) {
    setActiveLocalBaseUrl(info.baseUrl)
  }
  return info
}

export function getCsrfToken(): string {
  if (csrfTokenMemory) return csrfTokenMemory
  if (typeof document !== 'undefined') {
    const match = document.cookie.match(/(?:^|;\s*)argus_csrf=([^;]+)/)
    if (match?.[1]) return decodeURIComponent(match[1])
  }
  return ''
}

export function setCsrfToken(token: string | null): void {
  csrfTokenMemory = token || ''
}

function credentialKeyForServer(): string {
  const base = getApiBase() || 'same-origin'
  return `refresh_${base.replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 80)}`
}

function getCapacitorPlugin<T = any>(name: string): T | null {
  if (typeof window === 'undefined') return null
  return ((window as any).Capacitor?.Plugins?.[name] as T | undefined) || null
}

export async function saveNativeRefreshToken(token: string | null): Promise<void> {
  const platform = getPlatformKind()
  if (platform === 'web') return
  const key = credentialKeyForServer()
  if (platform === 'windows') {
    if (token) {
      await tauriInvoke('store_secure_secret', { key, value: token })
    } else {
      await tauriInvoke('delete_secure_secret', { key })
    }
    return
  }
  if (platform === 'android') {
    const secure = getCapacitorPlugin('ArgusSecureStorage')
    if (secure) {
      if (token) await secure.set({ key, value: token })
      else await secure.remove({ key })
      return
    }
    const prefs = getCapacitorPlugin('Preferences')
    if (prefs) {
      if (token) await prefs.set({ key, value: token })
      else await prefs.remove({ key })
    }
  }
}

export async function loadNativeRefreshToken(): Promise<string | null> {
  const platform = getPlatformKind()
  if (platform === 'web') return null
  const key = credentialKeyForServer()
  try {
    if (platform === 'windows') {
      const value = await tauriInvoke<string | null>('load_secure_secret', { key })
      return value || null
    }
    if (platform === 'android') {
      const secure = getCapacitorPlugin('ArgusSecureStorage')
      if (secure) {
        const res = await secure.get({ key })
        return res?.value || null
      }
      const prefs = getCapacitorPlugin('Preferences')
      if (prefs) {
        const res = await prefs.get({ key })
        return res?.value || null
      }
    }
  } catch {
    return null
  }
  return null
}

export async function testServerConnection(targetUrl: string): Promise<{
  ok: boolean
  url: string
  statusText: string
  version?: string
  guestEnabled?: boolean
  registrationOpen?: boolean
}> {
  const base = targetUrl.replace(/\/+$/, '')
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), 7000)
  try {
    const healthRes = await fetch(`${base}/api/health`, { signal: controller.signal, cache: 'no-store' })
    if (!healthRes.ok) {
      return { ok: false, url: base, statusText: `Server responded with HTTP ${healthRes.status}` }
    }
    const healthJson = await healthRes.json()
    const statusRes = await fetch(`${base}/api/v1/auth/status`, { signal: controller.signal, cache: 'no-store' })
    const statusJson = statusRes.ok ? await statusRes.json() : {}
    return {
      ok: true,
      url: base,
      statusText: `Connected to ${healthJson?.name || 'ARGUS'} v${healthJson?.version || '?'}`,
      version: healthJson?.version,
      guestEnabled: Boolean(statusJson?.guest_enabled),
      registrationOpen: Boolean(statusJson?.registration_open),
    }
  } catch (err) {
    const msg = err instanceof Error && err.name === 'AbortError'
      ? 'Connection timed out after 7 seconds'
      : (err instanceof Error ? err.message : 'Unable to reach ARGUS backend')
    return { ok: false, url: base, statusText: msg }
  } finally {
    window.clearTimeout(timer)
  }
}

export async function copyTextCrossPlatform(text: string): Promise<boolean> {
  if (isCapacitorNative()) {
    try {
      const clipboard = getCapacitorPlugin('Clipboard')
      if (clipboard) {
        await clipboard.write({ string: text })
        return true
      }
    } catch {
      // Fall back to navigator.clipboard
    }
  }
  try {
    await navigator.clipboard?.writeText(text)
    return true
  } catch {
    return false
  }
}

export async function downloadOrShareFile(blob: Blob, filename: string, mimeType = 'application/json'): Promise<void> {
  if (isCapacitorNative()) {
    try {
      const filesystem = getCapacitorPlugin('Filesystem')
      const share = getCapacitorPlugin('Share')
      if (filesystem && share) {
        const base64 = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader()
          reader.onload = () => {
            const result = String(reader.result || '')
            resolve(result.includes(',') ? result.split(',')[1] : result)
          }
          reader.onerror = () => reject(reader.error)
          reader.readAsDataURL(blob)
        })
        const saved = await filesystem.writeFile({
          path: filename,
          data: base64,
          directory: 'CACHE',
        })
        await share.share({
          title: filename,
          url: saved.uri,
          dialogTitle: `Share or save ${filename}`,
        })
        return
      }
    } catch {
      // Fall back to standard browser download if share sheet is dismissed or unsupported
    }
  }
  const url = URL.createObjectURL(new Blob([blob], { type: mimeType }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export async function pickImageCrossPlatform(source: 'camera' | 'photos'): Promise<File | null> {
  if (!isCapacitorNative()) return null
  const camera = getCapacitorPlugin('Camera')
  if (!camera) return null
  const photo = await camera.getPhoto({
    quality: 90,
    allowEditing: false,
    resultType: 'dataUrl',
    source: source === 'camera' ? 'CAMERA' : 'PHOTOS',
  })
  if (!photo?.dataUrl) return null
  const res = await fetch(photo.dataUrl)
  const blob = await res.blob()
  const ext = photo.format === 'png' ? 'png' : 'jpg'
  return new File([blob], `argus-capture-${Date.now()}.${ext}`, { type: blob.type || `image/${ext}` })
}
