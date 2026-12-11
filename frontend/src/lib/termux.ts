import { getPlatformKind, getServerConfig, hasEmbeddedAndroidBackend, openExternalUrl } from './platform'

export const TERMUX_ORIGIN = 'http://127.0.0.1:8000'
const TERMUX_PLAY_STORE = 'https://play.google.com/store/apps/details?id=com.termux'

export function usesTermuxConnection(): boolean {
  if (getPlatformKind() !== 'android' || hasEmbeddedAndroidBackend()) return false
  const { mode, serverUrl } = getServerConfig()
  if (mode !== 'server') return false
  return serverUrl === TERMUX_ORIGIN || serverUrl === 'http://localhost:8000'
}

type TermuxBridge = {
  getTermuxStatus?: () => Promise<{ installed: boolean }>
  openTermuxOrStore?: () => Promise<void>
}

function bridge(): TermuxBridge | undefined {
  return (window as any).Capacitor?.Plugins?.ArgusNetwork
}

export async function termuxInstalled(): Promise<boolean | undefined> {
  try {
    return (await bridge()?.getTermuxStatus?.())?.installed
  } catch {
    return undefined
  }
}

export async function openTermuxOrStore(): Promise<boolean> {
  try {
    const native = bridge()
    if (native?.openTermuxOrStore) {
      await native.openTermuxOrStore()
      return true
    }
    await openExternalUrl(TERMUX_PLAY_STORE)
    return true
  } catch {
    return false
  }
}
