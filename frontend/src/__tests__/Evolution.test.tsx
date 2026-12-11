import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { SearchPage, ReportsPage } from '../pages/UtilityPages'
import { AnalystPage } from '../pages/AnalystPage'
import { ModulesPage } from '../pages/ModulesPage'
import { ProviderScoutPage } from '../pages/ProviderScoutPage'
import { FindingGuideModal } from '../components/FindingGuideModal'
import { AIModePanel } from '../components/AIModePanel'
import { IntelligenceEnginePanel } from '../components/IntelligenceEnginePanel'
import { DorksPage } from '../pages/DorksPage'
import { GraphPage } from '../pages/GraphPage'
import { PalantirImageGeoPanel } from '../components/PalantirImageGeoPanel'
import { InvestigationsPage } from '../pages/InvestigationsPage'
import { Layout } from '../components/Layout'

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

describe('ARGUS 2.0 Frontend Components', () => {
  it('supports accessible mobile navigation open, Escape close, and scroll restoration', () => {
    vi.stubGlobal('matchMedia', vi.fn(() => ({
      matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn(),
    })))
    try {
      render(wrap(<Layout><div>Mobile layout content</div></Layout>))
      const menu = screen.getByRole('button', { name: /Open navigation menu/i })
      const sidebar = document.getElementById('primary-navigation')!
      expect(menu).toHaveAttribute('aria-expanded', 'false')
      expect(sidebar).toHaveAttribute('aria-hidden', 'true')
      fireEvent.click(menu)
      expect(menu).toHaveAttribute('aria-expanded', 'true')
      expect(sidebar).toHaveClass('mobile-open')
      expect(screen.getByRole('dialog', { name: 'Primary navigation' })).toHaveAttribute('aria-modal', 'true')
      expect(screen.getByRole('button', { name: 'Close navigation' })).toHaveFocus()
      expect(document.body.style.overflow).toBe('hidden')
      fireEvent.keyDown(document, { key: 'Escape' })
      expect(menu).toHaveAttribute('aria-expanded', 'false')
      expect(sidebar).not.toHaveClass('mobile-open')
      expect(document.body.style.overflow).toBe('')
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('keeps Provider Scout opt-in until external query disclosure is confirmed', async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve({
      ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => String(url).includes('/status')
        ? { sources: [{ id: 'github', configured: true, runtime_health: 'not_checked' }, { id: 'web', configured: false, runtime_health: 'not_checked' }] }
        : String(url).includes('/candidates') ? { items: [] }
          : { outcomes: { github: { status: 'completed', candidates: 0 } }, candidates_upserted: 0, execution: 'none', note: 'recommendation only' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    render(wrap(<ProviderScoutPage />))
    const searchButton = await screen.findByRole('button', { name: /Discover candidates/i })
    expect(searchButton).toBeDisabled()
    fireEvent.change(screen.getByPlaceholderText(/public social profile API client/i), { target: { value: 'generic provider query' } })
    expect(searchButton).toBeDisabled()
    const consent = screen.getByRole('checkbox', { name: /authorize sending this exact phrase/i })
    fireEvent.click(consent)
    expect(searchButton).toBeEnabled()
    fireEvent.change(screen.getByPlaceholderText(/public social profile API client/i), { target: { value: 'updated provider query' } })
    expect(consent).not.toBeChecked()
    expect(searchButton).toBeDisabled()
    fireEvent.click(consent)
    fireEvent.click(searchButton)
    expect(await screen.findByText(/recommendation only/i)).toBeInTheDocument()
    const sentBody = JSON.parse(fetchMock.mock.calls.find(([url]) => String(url).includes('/provider-scout/search'))?.[1]?.body as string)
    expect(sentBody.query).toBe('updated provider query')
    expect(sentBody.confirm_external_search).toBe(true)
  })

  it('renders SearchPage with question mode switch and example prompts', () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ items: [] }) }))
    render(wrap(<SearchPage />))
    const nlBtn = screen.getByRole('button', { name: /Ask a question/i })
    fireEvent.click(nlBtn)
    expect(screen.getByText(/Show entities that appear in more than one investigation/i)).toBeInTheDocument()
  })

  it('renders ReportsPage with PII redaction toggle', () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ items: [] }) }))
    render(wrap(<ReportsPage />))
    const checkbox = screen.getByRole('checkbox')
    expect(checkbox).not.toBeChecked()
    fireEvent.click(checkbox)
    expect(checkbox).toBeChecked()
  })

  it('renders AnalystPage with hypothesis and contradiction prompt chips', () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ items: [] }) }))
    render(wrap(<AnalystPage />))
    expect(screen.getByText(/What evidence contradicts current hypotheses\?/i)).toBeInTheDocument()
    expect(screen.getByText(/Generate competing hypotheses and missing evidence/i)).toBeInTheDocument()
  })

  it('renders ModulesPage with explicit unavailable status for inactive Google OAuth', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({
      modules: [],
      provider_integrations: [{ id: 'google_play_games', name: 'Google owner-authorized People / Play Games', configured: true, status: 'configured_but_unavailable', scope: 'OAuth token presence is reported only. Private requests are disabled.' }],
      plugins: [],
    }) }))
    render(wrap(<ModulesPage />))
    expect(screen.getByText(/Isolated Plugin SDK/i)).toBeInTheDocument()
    expect(await screen.findByText('Unavailable')).toBeInTheDocument()
    expect(screen.getByText(/OAuth token presence is reported only/i)).toBeInTheDocument()
  })

  it('renders FindingGuideModal with probability tier, how-to-find steps, and breach removal instructions', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({
        entity: {
          id: 42,
          type: 'breach',
          value: 'ExampleBreach',
          label: 'ExampleBreach',
          confidence: 0.94,
          probability_level: 'confirmed',
          probability_label: 'Confirmed (94%)',
          probability_factors: ['Multi-source agreement across 2 sources'],
          data: {
            provider: 'XposedOrNot',
            domain: 'example.org',
            xposed_records: 500000,
            data_classes: ['Passwords', 'Email addresses'],
            remediation: {
              severity: 'critical',
              immediate_actions: ['Rotate the password immediately.'],
              removal_channels: [{ target: 'XposedOrNot Privacy Shield', url: 'https://xposedornot.com/shield', action: 'Activate shield.' }],
              reality_note: 'Suppression stops public lookup only.',
            },
          },
        },
        how_to_find: {
          discovered_by_modules: ['email.breaches'],
          steps: ['Queried XposedOrNot public breach analytics API for example.org.'],
          verification_links: [{ label: 'XposedOrNot Check', url: 'https://xposedornot.com/' }],
          commands: ['curl -s https://api.xposedornot.com/v1/breaches'],
          evidence_trail: [],
        },
      }),
    }))

    render(wrap(<FindingGuideModal investigationId={1} entityId={42} onClose={() => {}} />))
    expect(await screen.findByText(/Confirmed \(94%\)/i)).toBeInTheDocument()
    expect(screen.getByText(/Queried XposedOrNot public breach analytics API/i)).toBeInTheDocument()
    expect(screen.getByText(/XposedOrNot Privacy Shield/i)).toBeInTheDocument()
    expect(screen.getByText(/curl -s https:\/\/api\.xposedornot\.com/i)).toBeInTheDocument()
  })

  it('renders AIModePanel with Manual, Hybrid, and Full AI modes', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({
        investigation_id: 1,
        ai_mode: 'ai_only',
        endpoint_configured: false,
        endpoint_allowed: false,
        cli_hint: 'argus ai build-prompts 1',
        mcp_command: 'argus mcp',
        tasks: [],
      }),
    }))

    render(wrap(<AIModePanel investigationId={7} target="alice@gmail.com" targetType="email" />))
    expect(await screen.findByText(/Endpoint blocked in Full AI/i)).toBeInTheDocument()
    expect(await screen.findByText(/Investigation ID: #7/i)).toBeInTheDocument()
    expect(await screen.findByText(/Full AI Agent Setup Prompt & Anti-Drift Playbook/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Copy Master Setup Prompt/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Manual/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Hybrid/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Full AI \(Agent\)/i })).toBeInTheDocument()
  })

  it('renders IntelligenceEnginePanel with ingestion form and decode preview', () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ items: [] }) }))
    render(wrap(<IntelligenceEnginePanel investigationId={1} />))
    expect(screen.getByText(/Universal Intelligence Ingestion, Decoding & Extraction/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Preview decode & extract/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Ingest, store evidence & correlate/i })).toBeInTheDocument()
  })

  it('renders DorksPage with GHDB compiler and custom builder', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/api/v1/dorks')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            categories: ['Files Containing Passwords', 'Google Drive & Docs OSINT'],
            total: 1,
            items: [{
              id: 'ghdb-01',
              category: 'Files Containing Passwords',
              title: 'Exposed .env secrets',
              description: 'Finds exposed env files',
              severity: 'high',
              compiled_query: 'site:example.com ext:env DB_PASSWORD',
              google_url: 'https://www.google.com/search?q=site%3Aexample.com',
              duckduckgo_url: 'https://duckduckgo.com/?q=site%3Aexample.com',
              bing_url: 'https://www.bing.com/search?q=site%3Aexample.com',
              github_url: 'https://github.com/search?q=example.com&type=code',
            }],
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => [] })
    }))
    render(wrap(<DorksPage />))
    expect(await screen.findByText(/Exposed \.env secrets/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Build Custom Dork/i })).toBeInTheDocument()
  })

  it('renders GraphPage with interactive canvas controls and lock toggle', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/graph')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({
            nodes: [
              { id: '1', data: { label: 'example.com', value: 'example.com', entityType: 'domain', confidence: 0.95 } },
              { id: '2', data: { label: 'public-user', value: 'public-user', entityType: 'username', confidence: 0.8 } },
            ],
            edges: [{ id: 'r11', source: '1', target: '2', label: 'authored', data: { relationshipId: 11, relationshipType: 'authored', relationshipFamily: 'social', confidence: 0.8, verificationStatus: 'directly_observed', evidenceIds: [], sources: [] } }],
            relationship_bundles: [{ id: 'bundle-abc', source: '1', target: '2', relationshipFamily: 'social', relationshipType: 'authored', direction: 'directed', count: 2, typeBreakdown: { authored: 2 }, memberRelationshipIds: ['r11', 'r12'], evidenceCount: 0, distinctProvenanceSourceIds: 0, independentSourceCount: null, confidenceDistribution: { values: [0.8, 0.9] }, verificationBreakdown: { directly_observed: 2 }, members: [] }],
            relationship_family_bundles: [{ id: 'bundle-family', source: '1', target: '2', relationshipFamily: 'social', relationshipType: 'social', direction: 'directed', count: 2, typeBreakdown: { authored: 2 }, memberRelationshipIds: ['r11', 'r12'], evidenceCount: 0, distinctProvenanceSourceIds: 0, independentSourceCount: null, confidenceDistribution: { values: [0.8, 0.9] }, verificationBreakdown: { directly_observed: 2 }, members: [] }],
            facets: { entity_types: [{ value: 'domain', count: 1 }, { value: 'username', count: 1 }], relationship_types: [{ value: 'authored', count: 2 }], relationship_families: [{ value: 'social', count: 2 }] },
            pagination: { total_entities: 2, limit: 250, offset: 0, has_more: false, eligible_relationships: 1, loaded_relationships: 1, omitted_relationships_due_to_node_page: 0, all_relationships_loaded: true },
            metrics: { density: 1, connected_components: 1, orphan_count: 0, top_degree_hubs: [], bridge_entities: [] },
          }),
        })
      }
      if (String(url).includes('/investigations')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({ items: [{ id: 1, title: 'Sample Inv', target: 'example.com', target_type: 'domain', status: 'completed' }] }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({}) })
    }))
    render(wrap(<GraphPage />))
    expect(await screen.findByRole('button', { name: /Reset/i })).toBeInTheDocument()
    fireEvent.change(screen.getAllByRole('combobox')[0], { target: { value: '1' } })
    expect(await screen.findByText(/Relationship display & filters/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Compact relationships/i })).toHaveClass('active')
    const allRelations = screen.getByRole('button', { name: 'Show all relationships' })
    fireEvent.click(allRelations)
    expect(allRelations).toHaveClass('active')
    expect(screen.getByText(/Relationship families and actual types/i)).toBeInTheDocument()
    const dragBtn = screen.getByRole('button', { name: /Drag/i })
    fireEvent.click(dragBtn)
    expect(screen.getByRole('button', { name: /Locked/i })).toBeInTheDocument()
  })

  it('renders PalantirImageGeoPanel with Multi-INT matrix and Image2Location form', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({
        disciplines: { geoint_imint_count: 1, socmint_humint_count: 2, cybint_techint_count: 3, evidence_count: 4, hypotheses_count: 1, social_engagement: { platforms_extracted: 2, posts: 5, comments: 1, reposts: 2 } },
        ranked_links: [],
        anomalies: [],
        image2location_preview: {
          investigation_id: 1,
          image_entity: null,
          forensics: { has_exif_gps: false, timezone_meridian_band: { offset: '+09:00', central_longitude: 135, band_min_lon: 112.5, band_max_lon: 157.5, explanation: '' }, solar_chronolocation: null, xmp_iptc_tags: {}, phone_country_priors: [] },
          candidates: [],
          ai_suggestions: ['Check EXIF OffsetTime +09:00 meridian band.'],
          saved_hypothesis_ids: [],
        },
        next_best_actions: [],
      }),
    }))
    render(wrap(<PalantirImageGeoPanel investigationId={1} imageEntities={[{ id: 9, label: 'Street Photo', value: 'upload://a.jpg' }]} />))
    expect(await screen.findByText(/Palantir Multi-INT OSINT Fusion Matrix/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Run Evidence-Based Image2Location/i })).toBeInTheDocument()
    expect(await screen.findByText(/Check EXIF OffsetTime \+09:00 meridian band/i)).toBeInTheDocument()
  })

  it('renders InvestigationsPage with Export all and Import buttons', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ items: [], total: 0, hidden_count: 0 }),
    }))
    render(wrap(<InvestigationsPage />))
    expect(await screen.findByRole('button', { name: /Export all/i })).toBeInTheDocument()
    expect(screen.getByText(/^Import$/i)).toBeInTheDocument()
  })
})
