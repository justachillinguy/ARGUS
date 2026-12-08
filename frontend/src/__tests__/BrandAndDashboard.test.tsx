import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ArgusBootScreen, ArgusEyeMark, ArgusLogoLockup } from '../components/ArgusBrand'
import { Layout } from '../components/Layout'
import { AuthPage } from '../pages/AuthPage'
import { DashboardPage } from '../pages/DashboardPage'
import { WorkspacePage } from '../pages/WorkspacePage'

function wrap(ui: React.ReactNode, initialPath = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialPath]}>{ui}</MemoryRouter>
    </QueryClientProvider>
  )
}

describe('ARGUS Brand Identity, Navigation & Operational Dashboard', () => {
  it('renders authoritative eye mark, wordmark lockup, and boot animation', () => {
    const { container } = render(
      <div>
        <ArgusEyeMark size={32} />
        <ArgusLogoLockup subtitle="INTELLIGENCE PLATFORM" />
        <ArgusBootScreen label="STARTING" />
      </div>,
    )
    const imgs = container.querySelectorAll('img[src="/argus-mark.svg"]')
    expect(imgs.length).toBe(3)
    expect(screen.getAllByText('ARGUS').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText('STARTING')).toBeInTheDocument()
  })

  it('supports sidebar collapse toggle and operational notification popover in Layout', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/api/v1/dashboard')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            unresolved_contradictions: 1,
            pending_resolutions: 1,
            recent_failed_runs: [{ id: 10, investigation_id: 2, module_id: 'domain.ct', error_message: 'Upstream 503' }],
            pending_resolution_items: [{ id: 4, investigation_id: 2, source_value: 'a@x.com', target_value: 'x.com', confidence: 0.85 }],
            source_summary: { registered_collectors: 38 },
            task_queue: { running: 1 },
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ items: [] }) })
    }))

    render(wrap(<Layout><div>Body</div></Layout>))
    const collapseBtn = screen.getByRole('button', { name: /Collapse sidebar/i })
    fireEvent.click(collapseBtn)
    expect(document.getElementById('primary-navigation')).toHaveClass('collapsed')

    const bell = screen.getByRole('button', { name: /Notifications/i })
    fireEvent.click(bell)
    expect(await screen.findByText(/Operational alerts/i)).toBeInTheDocument()
  })

  it('renders DashboardPage with real findings, degraded collector alert, agent activity, and beginner onboarding', async () => {
    localStorage.removeItem('argus_hide_onboarding')
    vi.stubGlobal('fetch', vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/api/v1/dashboard')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            active_investigations: 2,
            completed_investigations: 5,
            entities: 41,
            evidence: 19,
            relationships_count: 30,
            high_confidence_relationships: 18,
            unresolved_contradictions: 1,
            change_events: 3,
            active_hypotheses: 4,
            pending_resolutions: 1,
            module_runs: { completed: 12, failed: 1, running: 1 },
            task_queue: { queued: 2, running: 1, failed: 1 },
            agent_activity: {
              total_prompts: 3, pending_prompts: 1, executed_prompts: 2, approved_prompts: 1,
              recent_prompts: [{ id: 1, title: 'Correlate domain infrastructure', status: 'executed', execution_mode: 'hybrid', executed_by: 'analyst', investigation_title: 'Acme Corp' }],
            },
            recent_findings: [{ id: 8, investigation_id: 1, investigation_title: 'Acme Corp', type: 'ip', value: '93.184.216.34', label: '93.184.216.34', confidence: 0.94, source_count: 2 }],
            pending_resolution_items: [{ id: 3, investigation_id: 1, investigation_title: 'Acme Corp', classification: 'strong_candidate', confidence: 0.88, source_value: 'alice', target_value: 'alice@acme.org' }],
            recent_failed_runs: [{ id: 9, investigation_id: 1, investigation_title: 'Acme Corp', module_id: 'domain.ct', target_value: 'acme.org', error_message: 'HTTP 503' }],
            recent_graph_changes: [{ id: 7, investigation_id: 1, investigation_title: 'Acme Corp', change_type: 'new_entity', severity: 'medium', summary: 'Added IP 93.184.216.34' }],
            source_summary: { registered_collectors: 38, ai_configured: false, hibp_configured: false, google_oauth_ready: false },
          }),
        })
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({ items: [{ id: 1, public_id: 'abc12345', title: 'Acme Corp', target: 'acme.org', target_type: 'domain', mode: 'standard', status: 'running', entities_count: 41, evidence_count: 19, runs_count: 5, updated_at: '2026-12-08T00:00:00Z' }] }),
      })
    }))

    render(wrap(<DashboardPage />))
    expect(await screen.findByText(/NEW TO OSINT\? START IN 3 STEPS/i)).toBeInTheDocument()
    expect(await screen.findByText(/1 degraded/i)).toBeInTheDocument()
    expect(await screen.findByText(/Correlate domain infrastructure/i)).toBeInTheDocument()
    expect((await screen.findAllByText(/93\.184\.216\.34/i)).length).toBeGreaterThanOrEqual(1)
    expect(await screen.findByText(/Added IP 93\.184\.216\.34/i)).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/Quick investigation:/i)).toBeInTheDocument()
  })

  it('renders AuthPage with ARGUS lockup and eye mark', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ initialized: true, default_login_available: false }),
    }))
    const { container } = render(wrap(<AuthPage />))
    expect(await screen.findByText(/Welcome back, analyst\./i)).toBeInTheDocument()
    expect(container.querySelectorAll('img[src="/argus-mark.svg"]').length).toBeGreaterThanOrEqual(2)
  })

  it('renders WorkspacePage error state gracefully when API fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 404,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ detail: 'Investigation not found' }),
    }))
    render(wrap(
      <Routes>
        <Route path="/investigations/:id" element={<WorkspacePage />} />
      </Routes>,
      '/investigations/999',
    ))
    expect(await screen.findByText(/Investigation unavailable/i)).toBeInTheDocument()
    expect(screen.getByText(/Investigation not found/i)).toBeInTheDocument()
  })
})
