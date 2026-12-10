import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider, onlineManager } from '@tanstack/react-query'
import { initConnectivityAndPwa, probeBackendHealth, useConnectivity, workspaceStatusLabel } from '../lib/connectivity'
import { ManualDnsLookup } from '../components/ManualDnsLookup'
import { ensureAndroidLocalBackend, ensureDesktopLocalBackend, getApiBase, platformFetch, saveNativeRefreshToken, loadNativeRefreshToken, setServerConfig } from '../lib/platform'
import { useAuth } from '../store/auth'

const local = 'http://127.0.0.1:31025'
const key = 'a'.repeat(64)
const localInfo = { baseUrl: local, port: 31025, status: 'ready', accessKey: key }
const listeners = new Map<string, (event: any) => void>()
const removed = vi.fn()
let dispose: (() => void) | undefined

function installAndroid(status: 'online' | 'offline' | 'limited' = 'online') {
  vi.stubGlobal('Capacitor', {
    isNativePlatform: () => true,
    Plugins: {
      ArgusLocalBackend: { start: vi.fn().mockResolvedValue(localInfo) },
      ArgusNetwork: {
        getStatus: vi.fn().mockResolvedValue({ status }),
        addListener: vi.fn((name: string, handler: (event: any) => void) => {
          listeners.set(name, handler)
          return Promise.resolve({ remove: removed })
        }),
      },
    },
  })
}

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  useConnectivity.getState().setNetworkStatus('checking')
  useConnectivity.getState().setBackendStatus('starting')
  useAuth.getState().setUser({ id: 1, email: 'tester@example.test', display_name: 'Tester', role: 'analyst' })
})

afterEach(() => {
  dispose?.()
  dispose = undefined
  listeners.clear()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  useAuth.getState().clear()
  onlineManager.setOnline(true)
})

describe('independent runtime status and scope', () => {
  it('does not equate online with healthy or a local backend with offline', () => {
    expect(workspaceStatusLabel('local', 'ready', 'online')).toBe('Local workspace · online')
    expect(workspaceStatusLabel('local', 'ready', 'offline')).toBe('Local workspace · offline')
    expect(workspaceStatusLabel('local', 'ready', 'limited')).toContain('limited connectivity')
    expect(workspaceStatusLabel('remote', 'unavailable', 'online')).toBe('Backend unavailable')
  })

  it('honors native validation, permits local queries offline and keeps backend state independent', async () => {
    installAndroid('offline')
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
    dispose = initConnectivityAndPwa()
    await waitFor(() => expect(useConnectivity.getState().networkStatus).toBe('offline'))
    expect(onlineManager.isOnline()).toBe(true)
    useConnectivity.getState().setBackendStatus('ready')
    listeners.get('networkStatusChanged')?.({ status: 'limited' })
    expect(useConnectivity.getState().networkStatus).toBe('limited')
    expect(useConnectivity.getState().backendStatus).toBe('ready')
    listeners.get('networkStatusChanged')?.({ status: 'online' })
    expect(useConnectivity.getState().networkStatus).toBe('online')
    dispose()
    dispose = undefined
    await waitFor(() => expect(removed).toHaveBeenCalledTimes(2))
  })

  it('validates API identity rather than mistaking a captive portal for a healthy server', async () => {
    installAndroid('limited')
    await ensureAndroidLocalBackend()
    const fetch = vi.fn()
      .mockResolvedValueOnce(response({ status: 'ok', name: 'other app' }))
      .mockResolvedValueOnce(response({ status: 'ok', service: 'argus-api', version: '0.2.2' }))
    vi.stubGlobal('CapacitorWebFetch', fetch)
    useConnectivity.getState().setNetworkStatus('limited')
    await expect(probeBackendHealth()).rejects.toThrow('valid ARGUS health response')
    await expect(probeBackendHealth()).resolves.toEqual({ version: '0.2.2' })
    expect(useConnectivity.getState().networkStatus).toBe('limited')
    expect(new Headers(fetch.mock.calls[0][1].headers).get('X-Argus-Local-Key')).toBe(key)
  })

  it('rejects a Windows startup response missing the per-process key', async () => {
    const invoke = vi.fn().mockResolvedValueOnce(localInfo)
      .mockResolvedValueOnce({ ...localInfo, accessKey: undefined })
    vi.stubGlobal('__TAURI_INTERNALS__', { invoke })
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    await ensureDesktopLocalBackend()
    await expect(ensureDesktopLocalBackend()).rejects.toThrow('Invalid response')
    expect(getApiBase()).toBe('')
    await expect(platformFetch(local + '/api/health')).rejects.toThrow('unexpected request destination')
    expect(fetch).not.toHaveBeenCalled()
  })

  it('scopes the Windows process credential and keeps the local refresh token across port changes', async () => {
    const secrets = new Map()
    const ipc = vi.fn(async (command, args) => {
      if (command === 'ensure_local_backend') return localInfo
      if (command === 'store_secure_secret') secrets.set(args.key, args.value)
      if (command === 'load_secure_secret') return secrets.get(args.key) || null
    })
    vi.stubGlobal('__TAURI_INTERNALS__', { invoke: ipc })
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(response({})))
    vi.stubGlobal('fetch', fetch)
    await ensureDesktopLocalBackend()
    await saveNativeRefreshToken('windows-token')
    await platformFetch(`${local}/api/health`)
    expect(new Headers(fetch.mock.calls[0][1].headers).get('X-Argus-Local-Key')).toBe(key)
    expect(fetch.mock.calls[0][1].redirect).toBe('error')
    await expect(platformFetch('https://elsewhere.example/api/health')).rejects.toThrow('unexpected request destination')
    setServerConfig({ mode: 'server', serverUrl: 'https://resolve.example', allowInsecureLan: false })
    expect(await loadNativeRefreshToken()).toBeNull()
    await platformFetch('https://resolve.example/api/health')
    expect(new Headers(fetch.mock.calls[1][1].headers).has('X-Argus-Local-Key')).toBe(false)
    setServerConfig({ mode: 'local', serverUrl: '', allowInsecureLan: false })
    ipc.mockResolvedValueOnce({ ...localInfo, port: 31026, baseUrl: 'http://127.0.0.1:31026' })
    await ensureDesktopLocalBackend()
    expect(await loadNativeRefreshToken()).toBe('windows-token')
  })

  it('keeps manual DNS disabled offline and sends only the selected domain on explicit request after reconnecting', async () => {
    installAndroid()
    await ensureAndroidLocalBackend()
    useConnectivity.getState().setBackendStatus('ready')
    useConnectivity.getState().setNetworkStatus('offline')
    const nativeFetch = vi.fn().mockImplementation(async (url: string) => {
      if (url.endsWith('capabilities')) return response({ capabilities: { domain_dns: { status: 'available' } } })
      if (url.endsWith('dns-lookup')) return response({ domain: 'example.com', records: [{ type: 'A', value: '192.0.2.10' }], observed_at: '2026-12-10T00:00:00Z' })
      throw new Error('Unexpected request')
    })
    vi.stubGlobal('CapacitorWebFetch', nativeFetch)
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={queryClient}><ManualDnsLookup domain="example.com" /></QueryClientProvider>)
    const button = screen.getByRole('button', { name: /look up dns/i })
    expect(button).toBeDisabled()
    expect(await screen.findByText(/connect to the internet/i)).toBeInTheDocument()
    expect(nativeFetch).toHaveBeenCalledTimes(1)
    useConnectivity.getState().setNetworkStatus('online')
    await waitFor(() => expect(button).toBeEnabled())
    expect(nativeFetch).toHaveBeenCalledTimes(1)
    fireEvent.click(button)
    expect(await screen.findByText('192.0.2.10')).toBeInTheDocument()
    expect(JSON.parse(nativeFetch.mock.calls[1][1].body)).toEqual({ domain: 'example.com' })
    expect(nativeFetch).toHaveBeenCalledTimes(2)
  })
})
