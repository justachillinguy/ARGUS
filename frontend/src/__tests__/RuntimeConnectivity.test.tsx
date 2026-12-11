import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider, onlineManager } from '@tanstack/react-query'
import { initConnectivityAndPwa, probeBackendHealth, useConnectivity, workspaceStatusLabel } from '../lib/connectivity'
import { EmbeddedInvestigation } from '../components/EmbeddedInvestigation'
import { LocalCaseReview } from '../components/LocalCaseReview'
import { ManualDnsLookup } from '../components/ManualDnsLookup'
import { ensureAndroidLocalBackend, ensureDesktopLocalBackend, platformFetch, saveNativeRefreshToken, loadNativeRefreshToken, setServerConfig } from '../lib/platform'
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

  it('runs only an authorized local case after reconnecting, and reports saved evidence', async () => {
    installAndroid()
    await ensureAndroidLocalBackend()
    useConnectivity.getState().setBackendStatus('ready')
    useConnectivity.getState().setNetworkStatus('offline')
    const nativeFetch = vi.fn().mockImplementation(async (url: string) => {
      if (url.endsWith('capabilities')) return response({ capabilities: { domain_case_run: { status: 'available' } } })
      if (url.endsWith('/domain-cases/12/run')) return response({ domain: 'example.com', records: [{ type: 'A', value: '192.0.2.10' }], observed_at: '2026-12-10T00:00:00Z', evidence_id: 7 })
      throw new Error('Unexpected request')
    })
    vi.stubGlobal('CapacitorWebFetch', nativeFetch)
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const onSettled = vi.fn()
    render(<QueryClientProvider client={queryClient}><ManualDnsLookup domain="example.com" caseId={12} onSettled={onSettled} /></QueryClientProvider>)
    const button = screen.getByRole('button', { name: /run domain check/i })
    expect(button).toBeDisabled()
    expect(await screen.findByText(/connect to the internet/i)).toBeInTheDocument()
    expect(nativeFetch).toHaveBeenCalledTimes(1)
    useConnectivity.getState().setNetworkStatus('online')
    expect(button).toBeDisabled()
    fireEvent.click(screen.getByRole('checkbox', { name: /authorized to assess/i }))
    await waitFor(() => expect(button).toBeEnabled())
    expect(nativeFetch).toHaveBeenCalledTimes(1)
    fireEvent.click(button)
    expect(await screen.findByText('192.0.2.10')).toBeInTheDocument()
    expect(JSON.parse(nativeFetch.mock.calls[1][1].body)).toEqual({ authorized: true })
    expect(await screen.findByText(/saved to case/i)).toBeInTheDocument()
    expect(onSettled).toHaveBeenCalledOnce()
    expect(nativeFetch).toHaveBeenCalledTimes(2)
  })
  it('saves an offline hash review on the loopback backend without enabling the online routing action', async () => {
    installAndroid('offline')
    await ensureAndroidLocalBackend()
    useConnectivity.getState().setNetworkStatus('offline')
    useConnectivity.getState().setBackendStatus('ready')
    const nativeFetch = vi.fn(async (url: string, _init: RequestInit) => {
      if (url.endsWith('/runtime/capabilities')) {
        return response({ capabilities: {
          case_review: { status: 'available', targets: ['hash'], requires_internet: false },
          public_routing: { status: 'available', targets: ['ip'], requires_internet: true },
        }})
      }
      expect(url).toBe(`${local}/api/v1/runtime/cases/17/review`)
      return response({ facts: { Bits: 256 }, case_counts: { 'Saved evidence': 0 }, limitation: 'Format only.' })
    })
    vi.stubGlobal('CapacitorWebFetch', nativeFetch)
    const onSaved = vi.fn()
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={queryClient}>
      <LocalCaseReview caseId={17} targetType="hash" onSaved={onSaved} />
      <LocalCaseReview caseId={18} targetType="ip" action="routing" onSaved={onSaved} />
    </QueryClientProvider>)
    const button = screen.getByRole('button', { name: 'Review case data' })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(screen.getByRole('checkbox', { name: /authorized to look up/i }))
    expect(screen.getByRole('button', { name: 'Look up routing data' })).toBeDisabled()
    fireEvent.click(button)
    expect(await screen.findByText('256')).toBeInTheDocument()
    expect(screen.getByText(/review saved to evidence/i)).toBeInTheDocument()
    expect(onSaved).toHaveBeenCalledOnce()
    expect(nativeFetch).toHaveBeenCalledTimes(2)
    expect(new Headers(nativeFetch.mock.calls[1][1].headers).get('X-Argus-Local-Key')).toBe(key)
  })

  it('starts a durable embedded job and opens its real evidence when the worker finishes', async () => {
    installAndroid('online')
    await ensureAndroidLocalBackend()
    useConnectivity.getState().setNetworkStatus('online')
    useConnectivity.getState().setBackendStatus('ready')
    let queued = false
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith('/runtime/worker')) {
        return response({ worker: 'ready', database: 'ready', counts: {}, public_targets: ['domain'] })
      }
      expect(url).toBe(`${local}/api/v1/runtime/cases/19/job`)
      expect(new Headers(init?.headers).get('X-Argus-Local-Key')).toBe(key)
      if (init?.method === 'POST') {
        expect(JSON.parse(String(init.body))).toEqual({ include_public_sources: true })
        queued = true
        return response({ status: 'queued', reason: 'waiting_for_worker', completed_steps: 0, total_steps: 3,
          saved_steps: 0, step: 'Local case review', can_cancel: true }, 202)
      }
      return response(queued
        ? { status: 'completed', reason: '', completed_steps: 3, total_steps: 3, saved_steps: 3, can_cancel: false }
        : { status: 'created', reason: 'not_started', total_steps: 0, completed_steps: 0, saved_steps: 0, can_cancel: false })
    })
    vi.stubGlobal('CapacitorWebFetch', fetch)
    const openEvidence = vi.fn()
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={queryClient}>
      <EmbeddedInvestigation caseId={19} targetType="domain" target="example.com" onViewEvidence={openEvidence} />
    </QueryClientProvider>)
    const button = await screen.findByRole('button', { name: 'Run all supported steps' })
    await waitFor(() => expect(button).toBeEnabled())
    expect(screen.getByRole('button', { name: 'Review offline only' })).toBeEnabled()
    fireEvent.click(button)
    expect(await screen.findByText('Queued')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel run' })).toBeEnabled()
    const saved = await screen.findByRole('button', { name: 'View saved evidence' }, { timeout: 3500 })
    expect(screen.getByText('Completed')).toBeInTheDocument()
    fireEvent.click(saved)
    expect(openEvidence).toHaveBeenCalledOnce()
  })

})
