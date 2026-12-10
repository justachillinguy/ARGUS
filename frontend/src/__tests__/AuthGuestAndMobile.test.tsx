import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { AuthPage } from '../pages/AuthPage'
import { GuestConversionModal } from '../components/GuestConversionModal'
import { Layout } from '../components/Layout'
import { GraphPage } from '../pages/GraphPage'
import { SettingsPage } from '../pages/UtilityPages'
import { getApiBase, platformFetch, setServerConfig, testServerConnection, validateServerUrl } from '../lib/platform'
import { useAuth } from '../store/auth'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver
}

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  )
}

describe('Auth, Guest Sessions, Server Connection, and Mobile Navigation', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    useAuth.getState().clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('validates remote HTTPS requirement while allowing loopback HTTP', () => {
    expect(validateServerUrl('https://argus.example.org').valid).toBe(true)
    expect(validateServerUrl('http://127.0.0.1:8000').valid).toBe(true)
    expect(validateServerUrl('http://localhost:8000').valid).toBe(true)
    expect(validateServerUrl('http://remote.example.org').valid).toBe(false)
    expect(validateServerUrl('http://remote.example.org', true).valid).toBe(true)
    expect(validateServerUrl('https://user:pass@argus.example.org').valid).toBe(false)
  })

  it('renders AuthPage with Sign In, Create Account, Continue as Guest, and recovery note', async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/api/v1/auth/status')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            initialized: true,
            registration_open: true,
            guest_enabled: true,
            guest_retention_days: 7,
            password_recovery_configured: false,
          }),
        })
      }
      if (String(url).includes('/api/v1/auth/guest')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            access_token: 'guest-access',
            token_type: 'bearer',
            user: { id: 9, email: 'guest-abc@guest.argus.local', display_name: 'Guest Investigator', role: 'guest', is_guest: true },
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({}) })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(wrap(<AuthPage />))
    const guestBtn = await screen.findByRole('button', { name: /Continue as Guest/i })
    await waitFor(() => expect(guestBtn).toBeEnabled())
    expect(screen.getByRole('tab', { name: /Sign In/i })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Create Account/i })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Forgot password/i }))
    expect(await screen.findByText(/PASSWORD RECOVERY NOT CONFIGURED/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /Create Account/i }))
    fireEvent.change(screen.getByPlaceholderText('analyst@organization.com'), { target: { value: 'a@example.org' } })
    fireEvent.change(screen.getByPlaceholderText(/At least 12 characters/i), { target: { value: 'StrongPassword2026' } })
    fireEvent.change(screen.getByPlaceholderText(/Re-enter your password/i), { target: { value: 'DifferentPassword2026' } })
    fireEvent.click(screen.getByRole('button', { name: /Create Account/i }))
    expect(await screen.findByText(/Passwords do not match/i)).toBeInTheDocument()

    fireEvent.click(guestBtn)
    await waitFor(() => expect(useAuth.getState().user?.is_guest).toBe(true))
  })

  it('previews existing-account merge in GuestConversionModal before transferring', async () => {
    const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      if (String(url).includes('/api/v1/auth/status')) {
        return Promise.resolve({
          ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({ initialized: true, registration_open: true, guest_enabled: true }),
        })
      }
      if (String(url).includes('/api/v1/auth/guest/summary')) {
        return Promise.resolve({
          ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            guest_user_id: 5, investigations_count: 3, entities_count: 27, evidence_count: 184,
            relationships_count: 12, attachments_count: 12, annotations_count: 1, collections_count: 0,
            saved_searches_count: 0, intelligence_records_count: 0, search_fabric_runs_count: 0,
            has_data: true, guest_expires_at: new Date(Date.now() + 86400000 * 5).toISOString(), days_remaining: 5, created_at: null,
          }),
        })
      }
      if (String(url).includes('/api/v1/auth/guest/convert')) {
        const body = JSON.parse(String(init?.body || '{}'))
        if (!body.confirm_transfer) {
          return Promise.resolve({
            ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
            json: async () => ({
              preview: true,
              summary: { investigations_count: 3, entities_count: 27, evidence_count: 184, attachments_count: 12 },
              destination_user: { id: 1, email: 'analyst@example.org', display_name: 'Senior Analyst', role: 'analyst' },
            }),
          })
        }
        return Promise.resolve({
          ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            access_token: 'converted-jwt',
            token_type: 'bearer',
            user: { id: 1, email: 'analyst@example.org', display_name: 'Senior Analyst', role: 'analyst', is_guest: false },
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({}) })
    })
    vi.stubGlobal('fetch', fetchMock)

    const onClose = vi.fn()
    render(wrap(<GuestConversionModal onClose={onClose} initialTab="login" />))
    expect(await screen.findByText(/3 investigation\(s\) · 184 evidence record\(s\)/i)).toBeInTheDocument()

    fireEvent.change(screen.getByPlaceholderText(/argus or analyst/i), { target: { value: 'analyst@example.org' } })
    fireEvent.change(screen.getByPlaceholderText('Account password'), { target: { value: 'StrongPassword2026' } })
    fireEvent.click(screen.getByRole('button', { name: /Verify account & preview transfer/i }))
    expect(await screen.findByText(/Confirm workspace transfer/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Confirm transfer & sign in/i }))
    await waitFor(() => expect(useAuth.getState().user?.email).toBe('analyst@example.org'))
    expect(onClose).toHaveBeenCalled()
  })

  it('renders mobile bottom navigation and guest workspace banner in Layout, plus GraphPage list view and SettingsPage', async () => {
    useAuth.getState().setUser({
      id: 9,
      email: 'guest-1@guest.argus.local',
      display_name: 'Guest Investigator',
      role: 'guest',
      is_guest: true,
      guest_expires_at: new Date(Date.now() + 86400000 * 6).toISOString(),
    })

    vi.stubGlobal('fetch', vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/api/v1/auth/guest/summary')) {
        return Promise.resolve({
          ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            guest_user_id: 9, investigations_count: 1, entities_count: 2, evidence_count: 3,
            relationships_count: 1, attachments_count: 0, annotations_count: 0, collections_count: 0,
            saved_searches_count: 0, intelligence_records_count: 0, search_fabric_runs_count: 0,
            has_data: true, guest_expires_at: null, days_remaining: 6, created_at: null,
          }),
        })
      }
      if (String(url).includes('/graph')) {
        return Promise.resolve({
          ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            nodes: [
              { id: '1', data: { label: 'example.com', value: 'example.com', entityType: 'domain', confidence: 0.9 } },
              { id: '2', data: { label: '93.184.216.34', value: '93.184.216.34', entityType: 'ip', confidence: 0.9 } },
            ],
            edges: [{ id: 'r1', source: '1', target: '2', label: 'resolves_to', data: { relationshipType: 'resolves_to', confidence: 0.9, verificationStatus: 'directly_observed' } }],
            relationship_bundles: [{ id: 'b1', source: '1', target: '2', relationshipFamily: 'infrastructure', relationshipType: 'resolves_to', count: 1, typeBreakdown: { resolves_to: 1 }, memberRelationshipIds: ['r1'], verificationBreakdown: { directly_observed: 1 }, confidenceDistribution: { values: [0.9] }, members: [] }],
            relationship_family_bundles: [],
            facets: { relationship_families: [], relationship_types: [] },
            pagination: { total_entities: 2, limit: 250, offset: 0, has_more: false, eligible_relationships: 1, omitted_relationships_due_to_node_page: 0 },
            metrics: { density: 1, connected_components: 1, orphan_count: 0 },
          }),
        })
      }
      if (String(url).includes('/investigations')) {
        return Promise.resolve({
          ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({ items: [{ id: 1, title: 'Case 1', target: 'example.com', target_type: 'domain', status: 'completed' }] }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({}) })
    }))

    const { unmount } = render(wrap(<Layout><SettingsPage /></Layout>))
    expect(screen.getByRole('navigation', { name: /Mobile quick navigation/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Save to Account/i })).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: /Guest workspace retention/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Test connection/i })).toBeInTheDocument()
    unmount()

    render(wrap(<GraphPage />))
    const listBtn = await screen.findByRole('button', { name: /List view/i })
    fireEvent.click(listBtn)
    expect(await screen.findByText(/Compact relationship & entity view/i)).toBeInTheDocument()
    expect(await screen.findByText(/resolves to × 1/i)).toBeInTheDocument()
  })

  it('uses native CapacitorHttp on Android, ignores stale remote URL in local mode, and auto-opens ServerConnectionPanel on backend error', async () => {
    const requestMock = vi.fn().mockImplementation(async (opts: { url: string }) => {
      if (opts.url.endsWith('/api/health')) {
        return { status: 200, url: opts.url, headers: { 'content-type': 'application/json' }, data: { status: 'ok', name: 'ARGUS', version: '0.2.0' } }
      }
      if (opts.url.endsWith('/api/v1/auth/status')) {
        return { status: 200, url: opts.url, headers: { 'content-type': 'application/json' }, data: { initialized: true, registration_open: true, guest_enabled: true } }
      }
      throw new Error('Failed to connect to /127.0.0.1:8000')
    })

    vi.stubGlobal('Capacitor', {
      isNativePlatform: () => true,
      getPlatform: () => 'android',
      Plugins: { CapacitorHttp: { request: requestMock } },
    })

    // Switching back to local mode on Android must ignore a stale remote serverUrl
    setServerConfig({ mode: 'local', serverUrl: 'https://remote.example.org', allowInsecureLan: false })
    expect(getApiBase()).toBe('http://127.0.0.1:8000')

    // Unapproved LAN HTTP is blocked at app layer unless allowInsecureLan is true
    await expect(platformFetch('http://192.168.1.50:8000/api/health')).rejects.toThrow(/require HTTPS/i)
    setServerConfig({ mode: 'server', serverUrl: 'http://192.168.1.50:8000', allowInsecureLan: true })
    const res = await testServerConnection('http://192.168.1.50:8000')
    expect(res.ok).toBe(true)
    expect(requestMock).toHaveBeenCalledWith(expect.objectContaining({ url: 'http://192.168.1.50:8000/api/health', method: 'GET' }))

    // When backend fails to respond on Android, AuthPage auto-opens server settings and exposes Retry connection
    requestMock.mockRejectedValue(new Error('Failed to connect to /127.0.0.1:8000'))
    setServerConfig({ mode: 'local', serverUrl: 'http://127.0.0.1:8000', allowInsecureLan: false })
    render(wrap(<AuthPage />))
    expect(await screen.findByText(/Cannot reach local Termux backend at http:\/\/127\.0\.0\.1:8000/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Retry connection/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Apply endpoint/i })).toBeInTheDocument()
  })

  it('follows HTTP redirects safely on CapacitorHttp and strips Authorization cross-origin', async () => {
    const calls: Array<{ url: string; method: string; headers?: Record<string, string> }> = []
    const requestMock = vi.fn().mockImplementation(async (opts: any) => {
      calls.push({ url: opts.url, method: opts.method, headers: opts.headers })
      if (opts.url === 'https://old.example.org/api/v1/auth/status') {
        return { status: 302, headers: { Location: 'https://new.example.org/api/v1/auth/status' }, data: '' }
      }
      return { status: 200, url: opts.url, headers: { 'content-type': 'application/json' }, data: { ok: true } }
    })

    vi.stubGlobal('Capacitor', {
      isNativePlatform: () => true,
      getPlatform: () => 'android',
      Plugins: { CapacitorHttp: { request: requestMock } },
    })
    setServerConfig({ mode: 'server', serverUrl: 'https://old.example.org', allowInsecureLan: false })
    const res = await platformFetch('https://old.example.org/api/v1/auth/status', {
      method: 'POST',
      headers: { Authorization: 'Bearer secret-token' },
      body: '{}',
    })
    expect(res.status).toBe(200)
    expect(calls).toHaveLength(2)
    expect(calls[1].url).toBe('https://new.example.org/api/v1/auth/status')
    expect(calls[1].method).toBe('GET')
    expect(calls[1].headers?.Authorization).toBeUndefined()
  })

  it('renders Windows desktop minimize, maximize, and fullscreen controls in Layout and invokes Tauri commands', async () => {
    const invokeMock = vi.fn().mockResolvedValue(true)
    vi.stubGlobal('__TAURI_INTERNALS__', { invoke: invokeMock })
    useAuth.setState({ user: { id: 1, email: 'desktop@example.org', display_name: 'Desktop', role: 'analyst' } })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ items: [] }),
    }))

    render(wrap(<Layout><div>Body</div></Layout>))
    fireEvent.click(screen.getByRole('button', { name: /Minimize window/i }))
    fireEvent.click(screen.getByRole('button', { name: /Maximize window/i }))
    fireEvent.click(screen.getByRole('button', { name: /Enter fullscreen/i }))

    expect(invokeMock).toHaveBeenCalledWith('window_minimize', undefined)
    expect(invokeMock).toHaveBeenCalledWith('window_toggle_maximize', undefined)
    expect(invokeMock).toHaveBeenCalledWith('window_toggle_fullscreen', undefined)
  })
})
