import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { MapIntelligenceWorkspace } from '../components/MapIntelligenceWorkspace'
import { MapPage } from '../pages/MapPage'
import { MapIntelligenceResponse } from '../lib/api'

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

const sampleMapPayload: MapIntelligenceResponse = {
  investigation: { id: 1, public_id: 'abc123', title: 'Porto Target', target: 'acme.pt', target_type: 'organization' },
  score_methodology_note: 'Heuristic Geographic Evidence Support Score (0-100), not a statistically calibrated probability.',
  summary_metrics: {
    total_observations: 4,
    mapped_observations: 3,
    unique_areas: 2,
    mapped_areas: 2,
    independent_sources: 3,
    strongest_location: {
      area_id: 'area-porto',
      label: 'Porto, Portugal',
      support_score: 84,
      confidence_level: 'very_strong',
      confidence_label: 'Very strong (84/100)',
      lat: 41.1579,
      lon: -8.6291,
    },
    average_support_score: 61.5,
    contradictory_observations: 1,
    unmapped_findings_count: 1,
    telecom_context_count: 1,
    collapsed_duplicates_count: 12,
  },
  areas: [
    {
      area_id: 'area-porto',
      area_key: 'city|portugal|porto',
      label: 'Porto, Portugal',
      country: 'Portugal',
      country_code: 'PT',
      region: 'Norte',
      city: 'Porto',
      lat: 41.1579,
      lon: -8.6291,
      precision_level: 'address',
      accuracy_radius_m: 150,
      support_score: 84,
      confidence_level: 'very_strong',
      confidence_label: 'Very strong (84/100)',
      independent_source_count: 3,
      total_observation_count: 15,
      collapsed_duplicate_count: 12,
      contradiction_count: 1,
      has_contradiction: true,
      is_historical_only: false,
      location_roles: ['registered_organization', 'public_claim'],
      entities: [{ entity_id: 10, label: 'Acme PT', type: 'organization' }],
      supporting_source_groups: ['org_registry:acme', 'social:github', 'tls_cert:acme.pt'],
      observations: [
        {
          observation_id: 'geo-ev-42',
          investigation_id: 1,
          entity_id: 10,
          entity_scope_key: 'entity:10',
          entity_label: 'Acme PT',
          entity_type: 'organization',
          evidence_id: 42,
          module_id: 'org.public_profile',
          source_name: 'Companies Registry',
          source_url: 'https://registry.pt/acme',
          lat: 41.1579,
          lon: -8.6291,
          country: 'Portugal',
          country_code: 'PT',
          region: 'Norte',
          city: 'Porto',
          location_description: 'Porto, Norte, Portugal',
          precision_level: 'address',
          accuracy_radius_m: 150,
          source_reliability: 0.95,
          verification_status: 'verified_record',
          evidence_confidence: 0.95,
          is_direct: true,
          location_role: 'registered_organization',
          location_role_label: 'Registered organization / business address',
          source_independence_group: 'org_registry:acme',
          observation_timestamp: '2026-10-01T10:00:00Z',
          collection_timestamp: '2026-12-01T10:00:00Z',
          freshness_status: 'fresh',
          historical_validity_period: null,
          is_historical: false,
          is_contradicted: true,
          contradiction_reason: 'Conflicts with 1 observation elsewhere.',
          weight_breakdown: {
            source_reliability: 0.95,
            precision_weight: 0.95,
            verification_weight: 1.0,
            entity_link_weight: 1.0,
            temporal_weight: 1.0,
            evidence_weight: 0.9025,
          },
        },
      ],
      contradicting_observations: [
        {
          observation_id: 'geo-ev-99',
          location_description: 'Madrid, Spain',
          source_name: 'Public IP Geolocation',
          evidence_id: 99,
          evidence_weight: 0.22,
        },
      ],
      score_explanation: '3 independent source family(ies) support Porto, Portugal. Collapsed 12 duplicate/same-provider observation(s). Applied -10.5 contradiction penalty.',
      score_breakdown: {
        raw_support: 94.5,
        contradiction_penalty: 10.5,
        final_score: 84,
        independent_source_count: 3,
        collapsed_duplicates: 12,
      },
      first_seen: '2026-10-01T10:00:00Z',
      last_seen: '2026-12-01T10:00:00Z',
    },
    {
      area_id: 'area-madrid',
      area_key: 'city|spain|madrid',
      label: 'Madrid, Spain',
      country: 'Spain',
      country_code: 'ES',
      region: '',
      city: 'Madrid',
      lat: 40.4168,
      lon: -3.7038,
      precision_level: 'city',
      accuracy_radius_m: 25000,
      support_score: 24,
      confidence_level: 'weak',
      confidence_label: 'Weak (24/100)',
      independent_source_count: 1,
      total_observation_count: 1,
      collapsed_duplicate_count: 0,
      contradiction_count: 1,
      has_contradiction: true,
      is_historical_only: false,
      location_roles: ['network_approx'],
      entities: [{ entity_id: 10, label: 'Acme PT', type: 'organization' }],
      supporting_source_groups: ['geoip:1.2.3.4'],
      observations: [],
      contradicting_observations: [],
      score_explanation: '1 independent source family supports Madrid, Spain.',
      score_breakdown: { raw_support: 24, contradiction_penalty: 0, final_score: 24, independent_source_count: 1, collapsed_duplicates: 0 },
      first_seen: '2026-11-15T10:00:00Z',
      last_seen: '2026-11-15T10:00:00Z',
    },
  ],
  clusters: {
    countries: [
      { cluster_id: 'c-pt', level: 'country', label: 'Portugal', lat: 41.1579, lon: -8.6291, area_count: 1, area_ids: ['area-porto'], independent_source_count: 3, support_score: 84, confidence_level: 'very_strong', confidence_label: 'Very strong (84/100)', has_contradiction: true },
    ],
    regions: [],
    cities: [],
  },
  heatmap_points: [{ area_id: 'area-porto', label: 'Porto, Portugal', lat: 41.1579, lon: -8.6291, intensity: 0.84, independent_sources: 3, support_score: 84 }],
  observations: [
    {
      observation_id: 'geo-ev-42',
      investigation_id: 1,
      entity_id: 10,
      entity_scope_key: 'entity:10',
      entity_label: 'Acme PT',
      entity_type: 'organization',
      evidence_id: 42,
      module_id: 'org.public_profile',
      source_name: 'Companies Registry',
      source_url: 'https://registry.pt/acme',
      lat: 41.1579,
      lon: -8.6291,
      country: 'Portugal',
      country_code: 'PT',
      region: 'Norte',
      city: 'Porto',
      location_description: 'Porto, Norte, Portugal',
      precision_level: 'address',
      accuracy_radius_m: 150,
      source_reliability: 0.95,
      verification_status: 'verified_record',
      evidence_confidence: 0.95,
      is_direct: true,
      location_role: 'registered_organization',
      location_role_label: 'Registered organization / business address',
      source_independence_group: 'org_registry:acme',
      observation_timestamp: '2026-10-01T10:00:00Z',
      collection_timestamp: '2026-12-01T10:00:00Z',
      freshness_status: 'fresh',
      historical_validity_period: null,
      is_historical: false,
      is_contradicted: true,
      contradiction_reason: null,
      weight_breakdown: { source_reliability: 0.95, precision_weight: 0.95, verification_weight: 1.0, entity_link_weight: 1.0, temporal_weight: 1.0, evidence_weight: 0.9025 },
    },
  ],
  unmapped_findings: [
    {
      observation_id: 'geo-ev-55',
      investigation_id: 1,
      entity_id: 10,
      entity_scope_key: 'entity:10',
      entity_label: 'Acme PT',
      entity_type: 'organization',
      evidence_id: 55,
      module_id: 'web.mentions',
      source_name: 'Forum snippet',
      source_url: '',
      lat: null,
      lon: null,
      country: '',
      country_code: '',
      region: '',
      city: '',
      location_description: 'Unresolved Harbor Zone',
      precision_level: 'unresolved',
      accuracy_radius_m: null,
      source_reliability: 0.5,
      verification_status: 'unverified',
      evidence_confidence: 0.4,
      is_direct: false,
      location_role: 'public_claim',
      location_role_label: 'Public profile / social claim',
      source_independence_group: 'search_provider:forum',
      observation_timestamp: '2026-11-01T00:00:00Z',
      collection_timestamp: '2026-12-01T00:00:00Z',
      freshness_status: 'fresh',
      historical_validity_period: null,
      is_historical: false,
      is_contradicted: false,
      contradiction_reason: null,
      weight_breakdown: { source_reliability: 0.5, precision_weight: 0.25, verification_weight: 0.4, entity_link_weight: 1.0, temporal_weight: 1.0, evidence_weight: 0.05 },
    },
  ],
  telecom_context: [
    {
      evidence_id: 77,
      entity_id: 12,
      phone: '+351912345678',
      country_code: 351,
      region_code: 'PT',
      numbering_region: 'Portugal',
      timezones: ['Europe/Lisbon'],
      is_map_marker: false,
      limitation: 'Calling-code and numbering-plan region metadata never establish subscriber physical location.',
    },
  ],
  timeline: {
    events: [
      {
        observation_id: 'geo-ev-42',
        timestamp: '2026-10-01T10:00:00Z',
        location_description: 'Porto, Norte, Portugal',
        country: 'Portugal',
        city: 'Porto',
        lat: 41.1579,
        lon: -8.6291,
        source_name: 'Companies Registry',
        location_role: 'registered_organization',
        precision_level: 'address',
        is_historical: false,
        is_contradicted: false,
        evidence_id: 42,
        entity_id: 10,
      },
    ],
    shifts: [
      {
        entity_id: 10,
        from_location: 'Lisbon, Portugal',
        from_timestamp: '2022-01-01T00:00:00Z',
        to_location: 'Porto, Norte, Portugal',
        to_timestamp: '2026-10-01T10:00:00Z',
        historical_to_recent: true,
        note: 'Historical location differs from more recent observation.',
      },
    ],
    historical_count: 1,
    recent_count: 1,
  },
  intelligence_summary: {
    title: 'GEOGRAPHIC INTELLIGENCE SUMMARY',
    hypothesis_notice: 'Heuristic geographic evidence-support analysis — all location conclusions are analytical hypotheses, not proof of physical presence.',
    narrative: 'Strongest evidence concentration is in Porto, Portugal.',
    strongest_regions: [
      {
        area_id: 'area-porto',
        label: 'Porto, Portugal',
        support_score: 84,
        confidence_label: 'Very strong (84/100)',
        independent_sources: 3,
        supporting_source_groups: ['org_registry:acme', 'social:github', 'tls_cert:acme.pt'],
        relevance: '3 independent source families support Porto.',
        mapped: true,
      },
    ],
    approximate_observations_count: 1,
    approximate_observations: [],
    contradictions_count: 1,
    contradictions: [],
    temporal_shifts_count: 1,
    next_verification_steps: ['Verify street address against municipal registry.'],
  },
  available_filters: {
    sources: ['org.public_profile', 'ip.geolocation'],
    entities: [{ id: 10, label: 'Acme PT', type: 'organization' }],
    precision_levels: ['address', 'city', 'unresolved'],
    location_roles: ['registered_organization', 'network_approx'],
  },
  map_config: {
    tile_url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    tile_attribution: '© OpenStreetMap contributors',
    tile_max_zoom: 19,
    geocoding_provider: 'nominatim',
    requires_paid_api_key: false,
  },
}

describe('ARGUS Map Intelligence UI', () => {
  it('renders metrics, summary, interactive map legend, evidence link, unmapped findings, and telecom context', async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) =>
      Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => (String(url).includes('/geocode') ? { attempted: 1, resolved_count: 0 } : sampleMapPayload),
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(wrap(<MapIntelligenceWorkspace investigationId={1} />))

    expect(await screen.findByText(/GEOGRAPHIC INTELLIGENCE SUMMARY/i)).toBeInTheDocument()
    expect(screen.getAllByText(/Very strong \(84\/100\)/i).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/Collapsed 12 duplicate\/same-provider observation/i).length).toBeGreaterThan(0)
    expect(screen.getByText(/Unresolved Harbor Zone/i)).toBeInTheDocument()
    expect(screen.getByText(/Telecommunications Numbering Context/i)).toBeInTheDocument()
    expect(screen.getByText(/Not a physical location marker/i)).toBeInTheDocument()

    // Evidence provenance link navigates to original evidence in workspace
    const evLink = screen.getByRole('link', { name: /Evidence E42/i })
    expect(evLink).toHaveAttribute('href', '/investigations/1?tab=evidence&evidenceId=42')

    // Leaflet map lazy-loads with legend & layer controls
    expect(await screen.findByLabelText(/Map legend/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Heatmap/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Boundaries/i })).toBeInTheDocument()

    // Ranked area selection switches inspector
    fireEvent.click(screen.getByRole('button', { name: /#2 Madrid, Spain/i }))
    expect(screen.getByText(/1 independent source family supports Madrid, Spain/i)).toBeInTheDocument()

    // Filter triggers backend query param
    fireEvent.change(screen.getByLabelText(/Confidence filter/i), { target: { value: 'very_strong' } })
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes('confidence_level=very_strong'))).toBe(true)
    })

    // Bounded geocode action hits POST /map/geocode
    fireEvent.click(screen.getByRole('button', { name: /Geocode via Nominatim/i }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes('/map/geocode'))).toBe(true)
    })
  })

  it('renders empty state cleanly for an investigation without geographic observations', async () => {
    const emptyPayload: MapIntelligenceResponse = {
      ...sampleMapPayload,
      summary_metrics: {
        ...sampleMapPayload.summary_metrics,
        total_observations: 0,
        mapped_observations: 0,
        unique_areas: 0,
        mapped_areas: 0,
        independent_sources: 0,
        strongest_location: null,
        average_support_score: 0,
        contradictory_observations: 0,
        unmapped_findings_count: 0,
        telecom_context_count: 0,
        collapsed_duplicates_count: 0,
      },
      areas: [],
      observations: [],
      unmapped_findings: [],
      telecom_context: [],
      heatmap_points: [],
      timeline: { events: [], shifts: [], historical_count: 0, recent_count: 0 },
    }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => emptyPayload,
    }))

    render(wrap(<MapIntelligenceWorkspace investigationId={1} />))
    expect(await screen.findByText(/No geographic intelligence yet/i)).toBeInTheDocument()
  })

  it('renders API error state with retry action and MapPage empty investigation state', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ detail: 'Map engine error' }),
    }))
    render(wrap(<MapIntelligenceWorkspace investigationId={1} />))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Map engine error/i)
    expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument()

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ items: [] }),
    }))
    render(wrap(<MapPage />))
    expect(await screen.findByText(/No investigations yet/i)).toBeInTheDocument()
  })
})
