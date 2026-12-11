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
  accessKey?: string
}

const SERVER_CONFIG_KEY = 'argus_server_config_v1'
let csrfTokenMemory = ''
type GuardedBackendInfo = LocalBackendInfo & { accessKey: string }
let androidLocalBackend: GuardedBackendInfo | null = null
let desktopLocalBackend: GuardedBackendInfo | null = null
let startingEmbedded: Promise<string> | null = null

export function hasEmbeddedAndroidBackend(): boolean {
  return getPlatformKind() === 'android' &&
    typeof getCapacitorPlugin<{ start?: unknown }>('ArgusLocalBackend')?.start === 'function'
}

export function usesEmbeddedAndroidBackend(): boolean {
  return hasEmbeddedAndroidBackend() && getServerConfig().mode === 'local'
}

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
  const connectedOnlyAndroid = getPlatformKind() === 'android' && !hasEmbeddedAndroidBackend()
  const defaultMode: OperatingMode = connectedOnlyAndroid ? 'server' : 'local'
  const defaultUrl = ''
  try {
    const raw = localStorage.getItem(SERVER_CONFIG_KEY)
    if (!raw) return { mode: defaultMode, serverUrl: defaultUrl, allowInsecureLan: false }
    const parsed = JSON.parse(raw)
    return {
      mode: parsed?.mode === 'server' || connectedOnlyAndroid ? 'server' : 'local',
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

export function getApiBase(): string {
  const cfg = getServerConfig()
  const platform = getPlatformKind()
  if (cfg.mode === 'server' && (platform !== 'web' || cfg.serverUrl)) {
    return cfg.serverUrl.replace(/\/+$/, '')
  }
  if (platform === 'windows') {
    return desktopLocalBackend?.baseUrl || ''
  }
  if (platform === 'android') return cfg.mode === 'local' ? (androidLocalBackend?.baseUrl || '') : ''
  return (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '')
}

function isValidGuardedBackend(info: LocalBackendInfo): info is GuardedBackendInfo {
  return Number.isInteger(info.port) && info.port >= 1024 && info.port <= 65535 &&
    info.baseUrl === `http://127.0.0.1:${info.port}` && /^[a-f0-9]{64}$/.test(info.accessKey || '')
}

async function startDesktopBackend(cmd: 'ensure_local_backend' | 'restart_local_backend'): Promise<LocalBackendInfo | null> {
  if (!isTauriRuntime()) return null
  try {
    const info = await tauriInvoke<LocalBackendInfo>(cmd)
    if (!info || !isValidGuardedBackend(info)) {
      throw new Error('Invalid response from the embedded Windows backend.')
    }
    desktopLocalBackend = info
    return info
  } catch (error) {
    desktopLocalBackend = null
    throw error
  }
}

export function ensureDesktopLocalBackend(): Promise<LocalBackendInfo | null> {
  return startDesktopBackend('ensure_local_backend')
}

export function canRestartLocalBackend(): boolean {
  if (getServerConfig().mode !== 'local') return false
  if (isTauriRuntime()) return true
  return typeof getCapacitorPlugin<{restart?: unknown}>('ArgusLocalBackend')?.restart === 'function'
}

export async function restartLocalBackend(): Promise<void> {
  if (!canRestartLocalBackend()) throw new Error('Local backend restart is unavailable.')
  if (isTauriRuntime()) {
    await startDesktopBackend('restart_local_backend')
  } else {
    await startAndroidBackend('restart')
  }
}

async function startAndroidBackend(action: 'start' | 'restart'): Promise<string> {
  const local = getCapacitorPlugin<Record<'start' | 'restart', (() => Promise<LocalBackendInfo>) | undefined>>('ArgusLocalBackend')
  const call = local?.[action]
  if (!local || !call) throw new Error('This APK has no compatible embedded backend. Update ARGUS or choose Connected server.')
  const info = await call.call(local)
  if (info.status !== 'ready' || !isValidGuardedBackend(info)) {
    throw new Error('Invalid response from the embedded Android backend.')
  }
  androidLocalBackend = info
  return info.baseUrl
}

export function ensureAndroidLocalBackend(): Promise<string> {
  if (!startingEmbedded) {
    startingEmbedded = startAndroidBackend('start').finally(() => { startingEmbedded = null })
  }
  return startingEmbedded
}

function localBackendForRequest(): GuardedBackendInfo | null {
  if (getServerConfig().mode !== 'local') return null
  if (usesEmbeddedAndroidBackend()) return androidLocalBackend
  return isTauriRuntime() ? desktopLocalBackend : null
}

export function getNativeLocalHeaders(url: string, initial?: HeadersInit): Headers | null {
  const localBackend = localBackendForRequest()
  if (!localBackend) return null
  try {
    if (new URL(url, localBackend.baseUrl).origin !== localBackend.baseUrl ||
        !url.startsWith(`${localBackend.baseUrl}/api/`)) return null
  } catch {
    return null
  }
  const headers = new Headers(initial)
  headers.set('X-Argus-Local-Key', localBackend.accessKey)
  return headers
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

function legacyCredentialKeyForServer(): string {
  const base = getApiBase() || 'same-origin'
  return `refresh_${base.replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 80)}`
}

function credentialKeyForServer(): string {
  if (usesEmbeddedAndroidBackend()) return 'refresh_android_local_workspace'
  if (isTauriRuntime() && getServerConfig().mode === 'local') return 'refresh_windows_local_workspace'
  return legacyCredentialKeyForServer()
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
      if (key === 'refresh_windows_local_workspace') {
        await tauriInvoke('delete_secure_secret', { key: legacyCredentialKeyForServer() })
      }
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
      if (value) return value
      // Earlier builds keyed local credentials by the ephemeral port. If this
      // instance still has that port, move the token without touching remote slots.
      if (key === 'refresh_windows_local_workspace') {
        const previousKey = legacyCredentialKeyForServer()
        const previous = await tauriInvoke<string | null>('load_secure_secret', { key: previousKey })
        if (previous) {
          await tauriInvoke('store_secure_secret', { key, value: previous })
          await tauriInvoke('delete_secure_secret', { key: previousKey })
          return previous
        }
      }
      return null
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

function headersToRecord(headersInit?: HeadersInit): Record<string, string> {
  const out: Record<string, string> = {}
  if (!headersInit) return out
  const h = new Headers(headersInit)
  h.forEach((value, key) => {
    out[key] = value
  })
  return out
}

export function formatConnectionError(err: unknown, targetUrl: string): Error {
  if (err instanceof Error && err.name === 'AbortError') {
    const timeoutErr = new Error(`Connection timed out reaching ${targetUrl}`)
    timeoutErr.name = 'AbortError'
    return timeoutErr
  }
  const raw = err instanceof Error ? err.message : String(err || 'Unable to reach ARGUS backend')
  const lower = raw.toLowerCase()
  let targetOrigin = targetUrl
  let isLoopback = false
  try {
    const parsed = new URL(targetUrl)
    targetOrigin = parsed.origin
    isLoopback = isLoopbackHost(parsed.hostname)
  } catch {
    // Keep targetUrl as-is if relative
  }

  if (lower.includes('cleartext')) {
    return new Error(
      `Cleartext HTTP to ${targetOrigin} was blocked by Android network policy. Enable "Allow HTTP on a trusted local network" or use HTTPS.`,
    )
  }
  if (lower.includes('ssl') || lower.includes('cert') || lower.includes('trust anchor') || lower.includes('handshake')) {
    return new Error(`TLS/SSL certificate check failed for ${targetOrigin}: ${raw}`)
  }
  if (lower.includes('unable to resolve host') || lower.includes('unknownhost') || lower.includes('enotfound')) {
    return new Error(`Could not resolve server host at ${targetOrigin}. Check the server URL and network connection.`)
  }
  if (
    lower.includes('failed to fetch')
    || lower.includes('load failed')
    || lower.includes('networkerror')
    || lower.includes('failed to connect')
    || lower.includes('econnrefused')
    || lower.includes('connection refused')
    || lower.includes('timed out')
    || lower.includes('timeout')
  ) {
    if (getPlatformKind() === 'android' && isLoopback) {
      return new Error(
        `Cannot reach the Android backend at ${targetOrigin}. Retry local startup or check the Connected server settings.`,
      )
    }
    return new Error(`Cannot reach ARGUS backend at ${targetOrigin} (${raw}).`)
  }
  return err instanceof Error ? err : new Error(raw)
}

function normalizeNativeHeaders(raw: Record<string, unknown> | undefined): Headers {
  const out = new Headers()
  if (!raw || typeof raw !== 'object') return out
  for (const [k, v] of Object.entries(raw)) {
    if (v === undefined || v === null) continue
    if (Array.isArray(v)) {
      for (const item of v) {
        if (item !== undefined && item !== null) out.append(k, String(item))
      }
    } else {
      out.set(k, String(v))
    }
  }
  return out
}

const REDIRECT_STATUS_CODES = new Set([301, 302, 303, 307, 308])
const MAX_REDIRECT_HOPS = 5

export async function platformFetch(
  url: string,
  init: RequestInit & { timeoutMs?: number; explicitServerTest?: boolean } = {},
): Promise<Response> {
  const { timeoutMs, explicitServerTest, ...fetchInit } = init
  const platform = getPlatformKind()
  if (platform !== 'web' && /^https?:\/\//i.test(url)) {
    const cfg = getServerConfig()
    const check = validateServerUrl(url, cfg.allowInsecureLan)
    if (!check.valid) {
      throw new Error(check.error || 'Invalid ARGUS server URL')
    }
  }

  const localHeaders = explicitServerTest ? null : getNativeLocalHeaders(url, fetchInit.headers)
  if (localHeaders) {
    // Use the unpatched WebView fetch for SSE, binary downloads and multipart.
    // Never follow a redirect with the per-process credential.
    const webFetch = ((window as any).CapacitorWebFetch || window.fetch).bind(window)
    try {
      return await webFetch(url, { ...fetchInit, headers: localHeaders, credentials: 'omit', redirect: 'error', targetAddressSpace: 'loopback' })
    } catch (error) {
      throw formatConnectionError(error, url)
    }
  }
  if ((usesEmbeddedAndroidBackend() || (isTauriRuntime() && getServerConfig().mode === 'local')) && !explicitServerTest) {
    throw new Error('The embedded backend rejected an unexpected request destination.')
  }
  if (platform !== 'web' && getServerConfig().mode === 'server' && !/^https?:\/\//i.test(url)) {
    throw new Error('Add your ARGUS server URL in Connected server settings.')
  }

  const capHttp = isCapacitorNative() ? getCapacitorPlugin<any>('CapacitorHttp') : null
  if (capHttp?.request && !(fetchInit.body instanceof FormData) && /^https?:\/\//i.test(url)) {
    if (fetchInit.signal?.aborted) {
      const abortErr = new Error('The operation was aborted.')
      abortErr.name = 'AbortError'
      throw abortErr
    }
    let currentUrl = url
    let method = (fetchInit.method || 'GET').toUpperCase()
    const headers = headersToRecord(fetchInit.headers)
    const contentType = headers['content-type'] || headers['Content-Type'] || ''
    let data: unknown
    let dataType: string | undefined
    if (typeof fetchInit.body === 'string' && method !== 'GET' && method !== 'HEAD') {
      if (contentType.includes('application/json')) {
        try {
          data = JSON.parse(fetchInit.body)
        } catch {
          data = fetchInit.body
        }
        dataType = 'json'
      } else {
        data = fetchInit.body
        dataType = 'text'
      }
    }

    const runCapRequest = (opts: Record<string, unknown>) =>
      new Promise<any>((resolve, reject) => {
        const signal = fetchInit.signal
        const onAbort = () => {
          const abortErr = new Error('The operation was aborted.')
          abortErr.name = 'AbortError'
          reject(abortErr)
        }
        signal?.addEventListener('abort', onAbort, { once: true })
        Promise.resolve(capHttp.request(opts))
          .then((res) => {
            signal?.removeEventListener('abort', onAbort)
            resolve(res)
          })
          .catch((err) => {
            signal?.removeEventListener('abort', onAbort)
            reject(err)
          })
      })

    try {
      const cfg = getServerConfig()
      for (let hop = 0; hop <= MAX_REDIRECT_HOPS; hop++) {
        const requestOptions: Record<string, unknown> = {
          url: currentUrl,
          method,
          headers: { ...headers },
          connectTimeout: timeoutMs ?? 15000,
          readTimeout: timeoutMs ?? 30000,
          shouldEncodeUrlParams: false,
        }
        if (data !== undefined && method !== 'GET' && method !== 'HEAD') {
          requestOptions.data = data
          requestOptions.dataType = dataType
        }

        const nativeRes = await runCapRequest(requestOptions)
        const resHeaders = normalizeNativeHeaders(nativeRes?.headers)
        const status = Number(nativeRes?.status || 200)
        const location = resHeaders.get('location')
        if (
          REDIRECT_STATUS_CODES.has(status)
          && location
          && fetchInit.redirect !== 'manual'
          && hop < MAX_REDIRECT_HOPS
        ) {
          const resolvedUrl = new URL(location, currentUrl).toString()
          const check = validateServerUrl(resolvedUrl, cfg.allowInsecureLan)
          if (!check.valid) {
            throw new Error(check.error || 'Redirect blocked by server security policy')
          }
          if (new URL(resolvedUrl).origin !== new URL(currentUrl).origin) {
            for (const key of Object.keys(headers)) {
              const lower = key.toLowerCase()
              if (lower === 'authorization' || lower === 'x-csrf-token' || lower === 'cookie') {
                delete headers[key]
              }
            }
          }
          if (status === 303 || ((status === 301 || status === 302) && method === 'POST')) {
            method = 'GET'
            data = undefined
            dataType = undefined
          }
          currentUrl = resolvedUrl
          continue
        }

        const nullBody = status === 204 || status === 205 || status === 304
        let bodyText: string | null = null
        if (!nullBody && nativeRes?.data !== undefined && nativeRes?.data !== null) {
          bodyText = typeof nativeRes.data === 'string' ? nativeRes.data : JSON.stringify(nativeRes.data)
        }
        const response = new Response(bodyText, { status, headers: resHeaders })
        const finalUrl = nativeRes?.url || currentUrl
        if (finalUrl) {
          try {
            Object.defineProperty(response, 'url', { value: String(finalUrl) })
          } catch {
            // Ignore non-configurable url in older WebViews
          }
        }
        return response
      }
      throw new Error('Too many HTTP redirects while contacting ARGUS server')
    } catch (err) {
      throw formatConnectionError(err, currentUrl)
    }
  }

  try {
    return await fetch(url, { ...fetchInit, redirect: fetchInit.redirect || 'follow' })
  } catch (err) {
    throw formatConnectionError(err, url)
  }
}

export async function testServerConnection(targetUrl: string, explicitServerTest = false, requireArgus = false): Promise<{
  ok: boolean
  url: string
  statusText: string
  version?: string
  guestEnabled?: boolean
  registrationOpen?: boolean
  apiVersion?: number
}> {
  const base = targetUrl.replace(/\/+$/, '')
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), 7000)
  try {
    const healthRes = await platformFetch(`${base}/api/health`, {
      signal: controller.signal,
      cache: 'no-store',
      timeoutMs: 7000,
      explicitServerTest,
    })
    if (!healthRes.ok) {
      return { ok: false, url: base, statusText: `Server responded with HTTP ${healthRes.status}` }
    }
    const healthJson = await healthRes.json()
    if (requireArgus && (healthJson?.status !== 'ok' || healthJson?.service !== 'argus-api')) {
      return { ok: false, url: base, statusText: 'Not an ARGUS backend' }
    }
    const statusRes = await platformFetch(`${base}/api/v1/auth/status`, {
      signal: controller.signal,
      cache: 'no-store',
      timeoutMs: 7000,
      explicitServerTest,
    })
    const statusJson = statusRes.ok ? await statusRes.json() : {}
    if (requireArgus && (!statusRes.ok || !statusJson || typeof statusJson.guest_enabled !== 'boolean')) {
      return { ok: false, url: base, statusText: 'ARGUS authentication is not ready' }
    }
    return {
      ok: true,
      url: base,
      statusText: `Connected to ${healthJson?.name || 'ARGUS'} v${healthJson?.version || '?'}`,
      version: healthJson?.version,
      apiVersion: Number.isInteger(healthJson?.api_version) ? healthJson.api_version : undefined,
      guestEnabled: Boolean(statusJson?.guest_enabled),
      registrationOpen: Boolean(statusJson?.registration_open),
    }
  } catch (err) {
    const formatted = formatConnectionError(err, base)
    return { ok: false, url: base, statusText: formatted.message }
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

export async function openExternalUrl(rawUrl: string): Promise<void> {
  const url = rawUrl.trim()
  if (!/^https?:\/\//i.test(url)) return
  if (isTauriRuntime()) {
    try {
      await tauriInvoke('open_external_url', { url })
      return
    } catch {
      // Fallback below if IPC is unavailable
    }
  }
  window.open(url, '_blank', 'noopener,noreferrer')
}

export async function closeDesktopWindow(): Promise<void> {
  if (isTauriRuntime()) await tauriInvoke('window_close')
}

export async function minimizeDesktopWindow(): Promise<void> {
  if (!isTauriRuntime()) return
  await tauriInvoke('window_minimize')
}

export async function toggleDesktopMaximize(): Promise<boolean> {
  if (!isTauriRuntime()) return false
  return tauriInvoke<boolean>('window_toggle_maximize')
}

export async function getAppFullscreenState(): Promise<boolean> {
  if (isTauriRuntime()) {
    try {
      return await tauriInvoke<boolean>('window_is_fullscreen')
    } catch {
      return false
    }
  }
  return typeof document !== 'undefined' && Boolean(document.fullscreenElement)
}

export async function toggleAppFullscreen(): Promise<boolean> {
  if (isTauriRuntime()) {
    return tauriInvoke<boolean>('window_toggle_fullscreen')
  }
  if (typeof document === 'undefined') return false
  if (document.fullscreenElement) {
    await document.exitFullscreen?.()
    return false
  }
  await document.documentElement.requestFullscreen?.()
  return true
}
