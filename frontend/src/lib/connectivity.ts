import { onlineManager } from '@tanstack/react-query'
import { create } from 'zustand'
import { getApiBase, getPlatformKind, getServerConfig, platformFetch } from './platform'
import { usesTermuxConnection } from './termux'

export type WorkspaceMode = 'local' | 'remote'
export type BackendStatus = 'starting' | 'ready' | 'recovering' | 'unavailable' | 'error'
export type NetworkStatus = 'checking' | 'online' | 'offline' | 'limited'
export type CapabilityStatus = 'available' | 'requires_internet' | 'requires_configuration' | 'unsupported_platform' | 'temporarily_unavailable'

type ConnectivityState = {
  networkStatus: NetworkStatus
  backendStatus: BackendStatus
  backendDetail: string
  backendVersion: string | null
  updateAvailable: boolean
  waitingWorker: ServiceWorker | null
  installPromptEvent: any | null
  setNetworkStatus: (status: NetworkStatus) => void
  setBackendStatus: (status: BackendStatus, detail?: string, version?: string) => void
  setUpdateAvailable: (worker: ServiceWorker | null) => void
  setInstallPromptEvent: (event: any | null) => void
}

export const useConnectivity = create<ConnectivityState>((set) => ({
  networkStatus: 'checking',
  backendStatus: 'starting',
  backendDetail: '',
  backendVersion: null,
  updateAvailable: false,
  waitingWorker: null,
  installPromptEvent: null,
  setNetworkStatus: (networkStatus) => set({ networkStatus }),
  setBackendStatus: (backendStatus, backendDetail = '', backendVersion) =>
    set(backendVersion === undefined ? { backendStatus, backendDetail } : { backendStatus, backendDetail, backendVersion }),
  setUpdateAvailable: (waitingWorker) => set({ updateAvailable: Boolean(waitingWorker), waitingWorker }),
  setInstallPromptEvent: (installPromptEvent) => set({ installPromptEvent }),
}))

export function workspaceMode(): WorkspaceMode {
  return getServerConfig().mode === 'server' ? 'remote' : 'local'
}

export function workspaceStatusLabel(mode: WorkspaceMode, backend: BackendStatus, network: NetworkStatus): string {
  if (backend === 'starting') return mode === 'local' ? 'Starting local engine' : 'Checking connected server'
  if (backend === 'recovering') return mode === 'local' ? 'Recovering local engine' : 'Reconnecting to server'
  if (backend === 'unavailable' || backend === 'error') return 'Backend unavailable'
  if (mode === 'remote') return 'Connected server'
  if (network === 'limited') return 'Local workspace · limited connectivity'
  if (network === 'checking') return 'Local workspace · checking connectivity'
  return `Local workspace · ${network}`
}

export function useWorkspaceStatusLabel(): string {
  const network = useConnectivity((s) => s.networkStatus)
  const backend = useConnectivity((s) => s.backendStatus)
  return workspaceStatusLabel(workspaceMode(), backend, network)
}

type ListenerHandle = { remove: () => void | Promise<void> }
type NativeNetwork = {
  getStatus: () => Promise<{ status: NetworkStatus }>
  addListener?: (name: string, callback: (event: { status?: NetworkStatus }) => void) => ListenerHandle | Promise<ListenerHandle>
}

function nativeNetwork(): NativeNetwork | undefined {
  return (window as any).Capacitor?.Plugins?.ArgusNetwork
}

/** Browser link state is only a hint; Android uses OS-validated default-network state. */
function browserConnectionHint(): NetworkStatus {
  return navigator.onLine === false ? 'offline' : 'online'
}

function isNetworkStatus(value: unknown): value is NetworkStatus {
  return value === 'online' || value === 'offline' || value === 'limited' || value === 'checking'
}

export function initConnectivityAndPwa(): () => void {
  if (typeof window === 'undefined') return () => {}

  let disposed = false
  let nativeSequence = 0
  const native = nativeNetwork()
  const applyNative = (status: NetworkStatus | undefined) => {
    if (!disposed && isNetworkStatus(status)) useConnectivity.getState().setNetworkStatus(status)
  }
  const refreshNetwork = () => {
    if (!native?.getStatus) {
      useConnectivity.getState().setNetworkStatus(browserConnectionHint())
      return
    }
    const sequence = ++nativeSequence
    void native.getStatus().then(({ status }) => {
      if (sequence === nativeSequence) applyNative(status)
    }).catch(() => {
      // A broken native probe is not a verdict that the internet is offline.
      if (sequence === nativeSequence) applyNative(navigator.onLine === false ? 'offline' : 'checking')
    })
  }
  const onNativeChange = ({ status }: { status?: NetworkStatus }) => {
    ++nativeSequence
    applyNative(status)
  }
  const onResume = () => {
    if (disposed) return
    refreshNetwork()
    window.dispatchEvent(new Event('argus-native-resume'))
  }
  const subscriptions = [
    native?.addListener?.('networkStatusChanged', onNativeChange),
    native?.addListener?.('appResumed', onResume),
  ].filter(Boolean).map((subscription) => Promise.resolve(subscription).catch(() => undefined))

  // React Query's default browser-offline handler otherwise queues local usages
  // (including login and case creation) even when the embedded backend is healthy.
  onlineManager.setEventListener((setOnline) => {
    const sync = () => setOnline(
      (getPlatformKind() !== 'web' && workspaceMode() === 'local') || usesTermuxConnection() || navigator.onLine !== false,
    )
    window.addEventListener('online', sync)
    window.addEventListener('offline', sync)
    sync()
    return () => {
      window.removeEventListener('online', sync)
      window.removeEventListener('offline', sync)
    }
  })

  const onBeforeInstallPrompt = (event: Event) => {
    event.preventDefault()
    useConnectivity.getState().setInstallPromptEvent(event)
  }
  const onVisible = () => { if (!document.hidden) refreshNetwork() }

  window.addEventListener('online', refreshNetwork)
  window.addEventListener('offline', refreshNetwork)
  window.addEventListener('beforeinstallprompt', onBeforeInstallPrompt)
  document.addEventListener('visibilitychange', onVisible)
  refreshNetwork()

  if ('serviceWorker' in navigator && getPlatformKind() === 'web') {
    navigator.serviceWorker.register('/sw.js').then((reg) => {
      if (disposed) return
      if (reg.waiting) useConnectivity.getState().setUpdateAvailable(reg.waiting)
      reg.addEventListener('updatefound', () => {
        if (disposed) return
        const next = reg.installing
        if (!next) return
        next.addEventListener('statechange', () => {
          if (!disposed && next.state === 'installed' && navigator.serviceWorker.controller) {
            useConnectivity.getState().setUpdateAvailable(next)
          }
        })
      })
    }).catch(() => undefined)
  }

  return () => {
    disposed = true
    for (const subscription of subscriptions) void subscription.then((handle) => handle?.remove()).catch(() => undefined)
    window.removeEventListener('online', refreshNetwork)
    window.removeEventListener('offline', refreshNetwork)
    window.removeEventListener('beforeinstallprompt', onBeforeInstallPrompt)
    document.removeEventListener('visibilitychange', onVisible)
    onlineManager.setEventListener(() => () => undefined)
  }
}

/** A backend probe never updates internet status. In particular, loopback success
 * proves only that ARGUS is ready, not that an external provider can be reached. */
export async function probeBackendHealth(signal?: AbortSignal): Promise<{ version?: string }> {
  const apiBase = getApiBase()
  if (getPlatformKind() !== 'web' && !apiBase) throw new Error('No ARGUS server endpoint is configured.')
  const controller = new AbortController()
  const abort = () => controller.abort()
  if (signal?.aborted) abort()
  else signal?.addEventListener('abort', abort, { once: true })
  const timer = window.setTimeout(abort, 5000)
  try {
    const response = await platformFetch(`${apiBase}/api/health`, {
      signal: controller.signal, timeoutMs: 5000, cache: 'no-store', credentials: 'omit',
    })
    if (!response.ok) throw new Error(`ARGUS health check returned HTTP ${response.status}.`)
    const health = await response.json()
    if (health?.service !== 'argus-api' || health?.status !== 'ok') {
      throw new Error('The configured endpoint did not return a valid ARGUS health response.')
    }
    return { version: typeof health.version === 'string' && /^\d+\.\d+\.\d+[-+.\w]*$/.test(health.version) ? health.version : undefined }
  } finally {
    window.clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

export function applyPwaUpdate(): void {
  const { waitingWorker } = useConnectivity.getState()
  if (waitingWorker) {
    waitingWorker.postMessage({ type: 'SKIP_WAITING' })
    window.location.reload()
  }
}
