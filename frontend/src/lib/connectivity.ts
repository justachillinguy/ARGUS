import { create } from 'zustand'

export type ConnectivityStatus = 'online' | 'offline' | 'connecting' | 'syncing' | 'server_unavailable'

type ConnectivityState = {
  status: ConnectivityStatus
  detail: string
  updateAvailable: boolean
  waitingWorker: ServiceWorker | null
  installPromptEvent: any | null
  setStatus: (status: ConnectivityStatus, detail?: string) => void
  setUpdateAvailable: (worker: ServiceWorker | null) => void
  setInstallPromptEvent: (event: any | null) => void
}

export const useConnectivity = create<ConnectivityState>((set) => ({
  status: typeof navigator !== 'undefined' && navigator.onLine === false ? 'offline' : 'online',
  detail: '',
  updateAvailable: false,
  waitingWorker: null,
  installPromptEvent: null,
  setStatus: (status, detail = '') => set({ status, detail }),
  setUpdateAvailable: (waitingWorker) => set({ updateAvailable: Boolean(waitingWorker), waitingWorker }),
  setInstallPromptEvent: (installPromptEvent) => set({ installPromptEvent }),
}))

export function initConnectivityAndPwa(): () => void {
  if (typeof window === 'undefined') return () => {}

  const onOnline = () => {
    const cur = useConnectivity.getState().status
    if (cur === 'offline') useConnectivity.getState().setStatus('online', '')
  }
  const onOffline = () => {
    useConnectivity.getState().setStatus('offline', 'Device is offline. Live OSINT lookups require connectivity.')
  }
  const onBeforeInstallPrompt = (event: Event) => {
    event.preventDefault()
    useConnectivity.getState().setInstallPromptEvent(event)
  }

  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)
  window.addEventListener('beforeinstallprompt', onBeforeInstallPrompt)

  if ('serviceWorker' in navigator && !((window as any).__TAURI_INTERNALS__ || (window as any).Capacitor?.isNativePlatform?.())) {
    navigator.serviceWorker.register('/sw.js').then((reg) => {
      if (reg.waiting) {
        useConnectivity.getState().setUpdateAvailable(reg.waiting)
      }
      reg.addEventListener('updatefound', () => {
        const next = reg.installing
        if (!next) return
        next.addEventListener('statechange', () => {
          if (next.state === 'installed' && navigator.serviceWorker.controller) {
            useConnectivity.getState().setUpdateAvailable(next)
          }
        })
      })
    }).catch(() => undefined)
  }

  return () => {
    window.removeEventListener('online', onOnline)
    window.removeEventListener('offline', onOffline)
    window.removeEventListener('beforeinstallprompt', onBeforeInstallPrompt)
  }
}

export function applyPwaUpdate(): void {
  const { waitingWorker } = useConnectivity.getState()
  if (waitingWorker) {
    waitingWorker.postMessage({ type: 'SKIP_WAITING' })
    window.location.reload()
  }
}
