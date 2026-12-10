import {
  downloadOrShareFile,
  getApiBase,
  getNativeLocalHeaders,
  getCsrfToken,
  getPlatformKind,
  loadNativeRefreshToken,
  platformFetch,
  saveNativeRefreshToken,
  setCsrfToken,
} from './platform'
import { useConnectivity } from './connectivity'

export type User = {
  id: number
  email: string
  display_name: string
  role: string
  is_guest?: boolean
  guest_expires_at?: string | null
  session_expires_at?: string | null
  session_id?: string
  must_change_password?: boolean
}
export type AuthStatusResponse = {
  initialized: boolean
  initial_setup_required?: boolean
  registration_open: boolean
  public_registration_enabled?: boolean
  guest_enabled?: boolean
  guest_retention_days?: number
  password_recovery_configured?: boolean
  email_verification_configured?: boolean
  default_login_available?: boolean
  default_username?: string | null
}
export type AuthSessionResponse = {
  access_token: string
  token_type: string
  expires_in?: number
  csrf_token?: string
  refresh_token?: string
  user: User
  transfer?: Record<string, unknown>
}
export type GuestSummary = {
  guest_user_id: number
  investigations_count: number
  entities_count: number
  evidence_count: number
  relationships_count: number
  attachments_count: number
  annotations_count: number
  collections_count: number
  saved_searches_count: number
  intelligence_records_count: number
  search_fabric_runs_count: number
  has_data: boolean
  guest_expires_at: string | null
  days_remaining: number | null
  created_at: string | null
}
export type InvestigationMode = 'quick' | 'standard' | 'deep' | 'targeted' | 'monitoring' | 'manual'
export type AIInteractionMode = 'manual' | 'hybrid' | 'ai_only'
export type TargetType =
  | 'domain' | 'ip' | 'url' | 'email' | 'username' | 'name'
  | 'organization' | 'phone' | 'crypto' | 'hash' | 'cert' | 'asn' | 'image' | 'gaia'

export type Investigation = {
  id: number; public_id: string; title: string; description: string; target_type: string; target: string;
  status: string; mode?: InvestigationMode; ai_mode?: AIInteractionMode; max_hops?: number; max_tasks?: number;
  is_hidden?: boolean; exclude_from_correlation?: boolean;
  created_at: string; updated_at: string; entities_count: number; evidence_count: number; runs_count: number
}
export type InvestigationTargetItem = { id: number; target_type: string; target: string; is_primary: boolean; status: string }
export type Entity = {
  id: number; type: string; value: string; label: string; data: Record<string, unknown>;
  confidence: number; probability_level?: string; probability_label?: string; probability_factors?: string[];
  source_count?: number; is_primary_target?: boolean; first_seen: string; last_seen: string
}
export type Relationship = {
  id: number; source_id: number; target_id: number; source: string; target: string; type: string;
  explanation: string; confidence: number; probability_level?: string; probability_label?: string;
  verification_status?: string; is_inferred?: boolean; evidence_ids?: number[]; collection_source?: string
}
export type Evidence = {
  id: number; entity_id?: number | null; module_id: string; source_id?: string; source_name: string;
  source_url: string; collected_at: string; evidence_hash: string; confidence: number;
  source_reliability?: number; verification_status: string; observation_tier?: string;
  freshness_status?: string; version?: number; data: Record<string, unknown>
}
export type ModuleRun = {
  id: number; module_id: string; status: string; hop_depth?: number; priority?: number;
  target_value?: string; cache_hit?: boolean; started_at?: string; finished_at?: string;
  found_count: number; error_message: string
}
export type InvestigationTask = {
  id: number; module_id: string; target_type: string; target_value: string;
  status: string; priority: number; hop_depth: number; retry_count: number;
  reason: string; error_message: string
}
export type Contradiction = {
  id: number; investigation_id: number; entity_id?: number | null; category: string;
  severity: string; title: string; explanation: string; claim_a: Record<string, unknown>;
  claim_b: Record<string, unknown>; evidence_ids: number[]; status: string; resolution_note: string; detected_at: string
}
export type Hypothesis = {
  id: number; investigation_id: number; title: string; description: string; hypothesis_type: string;
  confidence: number; probability_level?: string; probability_label?: string;
  supporting_evidence_ids: number[]; contradictory_evidence_ids: number[];
  assumptions: string[]; missing_evidence: string[]; recommended_steps: string[];
  status: string; generated_by: string; created_at: string
}
export type EntityResolution = {
  id: number; investigation_id: number;
  source_entity: { id: number; type: string; value: string };
  target_entity: { id: number; type: string; value: string };
  target_investigation: { id: number; title: string };
  classification: string; confidence: number; probability_level?: string; probability_label?: string;
  matching_signals: { signal: string; weight: number; detail: string }[];
  conflicting_signals: { signal: string; weight: number; detail: string }[];
  evidence_count: number; source_reliability: number; explanation: string; decision_state: string
}
export type PlayCatalogItem = {
  id: string; name: string; category: string; developer: string;
  developer_website?: string; developer_email?: string; installs?: number; rating?: number;
}
export type ImportantAppItem = {
  name: string; category: string; play_package: string; bundle_id: string; play_url: string;
  developer: string; domain: string; is_game: boolean; supports_email_check: boolean;
  supports_username_check: boolean; supports_breach_correlation: boolean; osint_notes?: string;
}
export type AITaskPromptItem = {
  id: number; investigation_id: number; task_key: string; title: string; category: string;
  target_app: string; execution_mode: AIInteractionMode; prompt_text: string;
  status: string; response_text: string; proposed_actions: Record<string, unknown>[];
  executed_by: string; created_at?: string; updated_at?: string;
}
export type AIModeWorkspace = {
  investigation_id: number; ai_mode: AIInteractionMode; endpoint_configured: boolean;
  endpoint_allowed: boolean; cli_hint: string; mcp_command: string; tasks: AITaskPromptItem[];
}
export type ExtractedAttributeItem = {
  id?: number; record_id?: number; evidence_id?: number | null;
  original_field_name: string; normalized_field_name: string; semantic_type: string;
  original_value: string; normalized_value: string; source_platform: string; source_url: string;
  collection_timestamp?: string | null; source_timestamp?: string | null;
  extraction_method: string; confidence: number; language: string; is_duplicate?: boolean;
  metadata?: Record<string, unknown>;
}
export type EncodingCandidate = {
  original_text: string; candidate_decoded_text: string; transformation: string;
  transformation_chain?: string[]; layer_depth?: number; confidence: number;
  explanation: string; reversibility: string; validation_status: string;
}
export type ExtractedUrlItem = {
  raw_reference: string; normalized_url: string; scheme: string; domain: string;
  hostname: string; subdomain: string; path: string; is_defanged: boolean;
  extraction_kind: string; origin: string; safe_public_host: boolean;
  platform: string; platform_identifier_type: string; platform_identifier: string;
  redirect_targets?: string[]; enrichment?: Record<string, unknown>;
}
export type IntelligenceRecordItem = {
  id: number; investigation_id: number; evidence_id?: number | null; title: string;
  content_format: string; source_platform: string; source_url: string; source_key: string;
  collection_timestamp?: string | null; source_timestamp?: string | null;
  raw_content: string; raw_hash: string; language: string;
  source_reliability: number; extraction_confidence: number; version: number;
  analysis: Record<string, any>;
  encoding_analysis: { statistics?: Record<string, any>; candidates_count?: number; candidates?: EncodingCandidate[]; decoded_layers?: any[]; has_nested_encoding?: boolean };
  extracted_urls: ExtractedUrlItem[];
  historical_diff: { has_previous?: boolean; previous_record_id?: number; version?: number; added_fields?: any[]; removed_fields?: any[]; changed_attributes?: any[]; timestamp_inconsistencies?: string[] };
  attributes?: ExtractedAttributeItem[];
}
export type TimelineEvent = {
  kind: 'evidence' | 'change'; id: number; timestamp: string; title: string;
  detail: string; severity: string; corroborated?: boolean
}
export type AnnotationItem = {
  id: number; target_kind: string; target_id?: number | null; note: string; tags: string[]; created_at: string
}
export type CrossMatch = { entity_type: string; value: string; reason: string; investigation_id: number; investigation_title: string; investigation_target: string }
export type RiskSignal = { severity: string; category: string; detail: string }
export type PivotSuggestion = { target_type: string; target: string; title: string; reason: string }
export type BreachRemediation = {
  severity: string;
  immediate_actions: string[];
  removal_channels: { target: string; url: string; action: string }[];
  reality_note: string;
}
export type BreachDetailItem = {
  name: string; date: string; provider: string; domain?: string; industry?: string;
  xposed_records?: number; password_data_implicated?: boolean; verified?: boolean;
  data_classes?: string[]; references?: string[]; stealer_family?: string; remediation?: BreachRemediation;
}
export type AppMatrixRow = {
  service: string; icon_url?: string; developer?: string; category?: string;
  registered: boolean; breached: boolean; is_game?: boolean;
  play_games_oauth_required?: boolean; account_note?: string;
  profile_urls: string[]; usernames: string[]; emails?: string[]; matched_by?: string[];
  account_status_label?: string;
  breaches: BreachDetailItem[]; data_classes: string[];
  store_url?: string; play_url?: string; play_package?: string; installs?: number;
  confidence?: number | null; confidence_basis?: string; verification?: string;
  probability_level?: string; probability_label?: string;
}
export type Correlations = {
  cross_investigation_matches?: CrossMatch[];
  hub_entities?: { value: string; connections: number }[];
  risk_signals?: RiskSignal[];
  recommended_pivots?: PivotSuggestion[];
  app_matrix?: AppMatrixRow[];
  resolutions_count?: number;
  unresolved_contradictions?: number
}
export type AISummary = { provider: string; summary_text: string; correlations?: Correlations; evidence_count: number; updated_at?: string | null }
export type InvestigationDetail = {
  investigation: Investigation;
  targets?: InvestigationTargetItem[];
  entities: Entity[];
  relationships?: Relationship[];
  evidence: Evidence[];
  ai_summary?: AISummary;
  contradictions?: Contradiction[];
  hypotheses?: Hypothesis[];
  resolutions?: EntityResolution[];
  timeline?: TimelineEvent[];
  annotations?: AnnotationItem[];
  monitoring?: { enabled: boolean; interval_minutes: number; budget_tasks: number; next_run_at?: string | null } | null;
  tasks?: InvestigationTask[];
  module_runs: ModuleRun[]
}
export type UploadedImage = { target: string; filename: string; original_name: string; format: string; width: number; height: number; size_bytes: number }

export type GeoObservation = {
  observation_id: string
  investigation_id: number
  entity_id: number | null
  entity_scope_key: string
  entity_label: string
  entity_type: string
  evidence_id: number | null
  module_id: string
  source_name: string
  source_url: string
  lat: number | null
  lon: number | null
  geocoded_from_cache?: boolean
  country: string
  country_code: string
  region: string
  city: string
  location_description: string
  precision_level: string
  accuracy_radius_m: number | null
  source_reliability: number
  verification_status: string
  evidence_confidence: number
  is_direct: boolean
  location_role: string
  location_role_label: string
  source_independence_group: string
  observation_timestamp: string | null
  collection_timestamp: string | null
  freshness_status: string
  historical_validity_period: { start?: string; end?: string; is_historical?: boolean } | null
  is_historical: boolean
  is_contradicted: boolean
  contradiction_reason: string | null
  weight_breakdown: {
    source_reliability: number
    precision_weight: number
    verification_weight: number
    entity_link_weight: number
    temporal_weight: number
    evidence_weight: number
  }
}

export type MapArea = {
  area_id: string
  area_key: string
  label: string
  country: string
  country_code: string
  region: string
  city: string
  lat: number | null
  lon: number | null
  precision_level: string
  accuracy_radius_m: number | null
  support_score: number
  confidence_level: 'weak' | 'moderate' | 'strong' | 'very_strong'
  confidence_label: string
  independent_source_count: number
  total_observation_count: number
  collapsed_duplicate_count: number
  contradiction_count: number
  has_contradiction: boolean
  is_historical_only: boolean
  location_roles: string[]
  entities: { entity_id: number; label: string; type: string }[]
  supporting_source_groups: string[]
  observations: GeoObservation[]
  contradicting_observations: {
    observation_id: string
    location_description: string
    source_name: string
    evidence_id: number | null
    evidence_weight: number
  }[]
  score_explanation: string
  score_breakdown: {
    raw_support: number
    contradiction_penalty: number
    final_score: number
    independent_source_count: number
    collapsed_duplicates: number
  }
  first_seen: string | null
  last_seen: string | null
}

export type AdminCluster = {
  cluster_id: string
  level: 'country' | 'region' | 'city'
  label: string
  lat: number
  lon: number
  area_count: number
  area_ids: string[]
  independent_source_count: number
  support_score: number
  confidence_level: 'weak' | 'moderate' | 'strong' | 'very_strong'
  confidence_label: string
  has_contradiction: boolean
}

export type HeatmapPoint = {
  area_id: string
  label: string
  lat: number
  lon: number
  intensity: number
  independent_sources: number
  support_score: number
}

export type TelecomContextItem = {
  evidence_id: number | null
  entity_id: number | null
  phone: string
  country_code: number | null
  region_code: string
  numbering_region: string
  timezones: string[]
  is_map_marker: boolean
  limitation: string
}

export type MapIntelligenceResponse = {
  investigation: { id: number; public_id: string; title: string; target: string; target_type: string }
  score_methodology_note: string
  summary_metrics: {
    total_observations: number
    mapped_observations: number
    unique_areas: number
    mapped_areas: number
    independent_sources: number
    strongest_location: {
      area_id: string
      label: string
      support_score: number
      confidence_level: string
      confidence_label: string
      lat: number | null
      lon: number | null
    } | null
    average_support_score: number
    contradictory_observations: number
    unmapped_findings_count: number
    telecom_context_count: number
    collapsed_duplicates_count: number
  }
  areas: MapArea[]
  clusters: { countries: AdminCluster[]; regions: AdminCluster[]; cities: AdminCluster[] }
  heatmap_points: HeatmapPoint[]
  observations: GeoObservation[]
  unmapped_findings: GeoObservation[]
  telecom_context: TelecomContextItem[]
  timeline: {
    events: {
      observation_id: string
      timestamp: string
      location_description: string
      country: string
      city: string
      lat: number | null
      lon: number | null
      source_name: string
      location_role: string
      precision_level: string
      is_historical: boolean
      is_contradicted: boolean
      evidence_id: number | null
      entity_id: number | null
    }[]
    shifts: {
      entity_id: number | null
      from_location: string
      from_timestamp: string
      to_location: string
      to_timestamp: string
      historical_to_recent: boolean
      note: string
    }[]
    historical_count: number
    recent_count: number
  }
  intelligence_summary: {
    title: string
    hypothesis_notice: string
    narrative: string
    strongest_regions: {
      area_id: string
      label: string
      support_score: number
      confidence_label: string
      independent_sources: number
      supporting_source_groups: string[]
      relevance: string
      mapped: boolean
    }[]
    approximate_observations_count: number
    approximate_observations: {
      observation_id: string
      location_description: string
      location_role: string
      precision_level: string
      source_name: string
    }[]
    contradictions_count: number
    contradictions: {
      area_label: string
      support_score: number
      conflicting_observations: { observation_id: string; location_description: string; source_name: string }[]
    }[]
    temporal_shifts_count: number
    next_verification_steps: string[]
  }
  available_filters: {
    sources: string[]
    entities: { id: number; label: string; type: string }[]
    precision_levels: string[]
    location_roles: string[]
  }
  map_config: {
    tile_url: string
    tile_attribution: string
    tile_max_zoom: number
    geocoding_provider: string
    requires_paid_api_key: boolean
  }
}

const TOKEN_KEY = 'argus_session_token'
let accessTokenMemory: string | null = null
let refreshInFlight: Promise<AuthSessionResponse | null> | null = null

export const getToken = () => {
  if (accessTokenMemory) return accessTokenMemory
  try {
    return sessionStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export const setToken = (token: string | null) => {
  accessTokenMemory = token
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token)
    else sessionStorage.removeItem(TOKEN_KEY)
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

function apiUrl(path: string): string {
  const base = getApiBase()
  return `${base}${path}`
}

function uploadedMediaPath(targetOrFilename: string): string {
  const filename = targetOrFilename.replace(/^upload:\/\//, '').replace(/^\/api\/v1\/media\//, '')
  if (!/^[a-f0-9]{32}\.(?:jpg|jpeg|png|webp|gif|tif|tiff)$/.test(filename)) {
    throw new Error('Invalid uploaded-media reference')
  }
  return apiUrl(`/api/v1/media/${encodeURIComponent(filename)}`)
}

export async function fetchUploadedMedia(targetOrFilename: string, signal?: AbortSignal): Promise<Blob> {
  const headers = new Headers()
  headers.set('Accept', 'image/*')
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await platformFetch(uploadedMediaPath(targetOrFilename), { headers, signal })
  if (!response.ok) throw new Error(`Unable to load private media (${response.status})`)
  return response.blob()
}

function parseSseBlock(block: string): { id: string; event: string; data: string } | null {
  let id = ''
  let event = 'message'
  const data: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (!line || line.startsWith(':')) continue
    const separator = line.indexOf(':')
    const field = separator < 0 ? line : line.slice(0, separator)
    const value = separator < 0 ? '' : line.slice(separator + 1).replace(/^ /, '')
    if (field === 'id' && !value.includes('\0')) id = value
    else if (field === 'event') event = value || 'message'
    else if (field === 'data') data.push(value)
  }
  return data.length ? { id, event, data: data.join('\n') } : null
}

export function streamInvestigationEvents(
  id: number,
  onEvent: (event: string, data: string) => void,
  signal: AbortSignal,
): void {
  const wait = (ms: number) => new Promise<void>((resolve) => {
    let timer = 0
    const finish = () => {
      window.clearTimeout(timer)
      signal.removeEventListener('abort', finish)
      resolve()
    }
    timer = window.setTimeout(finish, ms)
    signal.addEventListener('abort', finish, { once: true })
  })
  void (async () => {
    let cursor = ''
    let retry = 1000
    while (!signal.aborted) {
      try {
        const headers = new Headers({ Accept: 'text/event-stream' })
        const token = getToken()
        if (token) headers.set('Authorization', `Bearer ${token}`)
        if (cursor) headers.set('Last-Event-ID', cursor)
        const sseFetch = (typeof window !== 'undefined' && (window as any).CapacitorWebFetch) || fetch
        const endpoint = apiUrl(`/api/v1/investigations/${id}/events`)
        const response = getNativeLocalHeaders(endpoint)
          ? await platformFetch(endpoint, { headers, signal })
          : await sseFetch(endpoint, { headers, signal })
        if (response.status === 401 || response.status === 403) return
        if (!response.ok || !response.body) throw new Error(`Event stream failed (${response.status})`)
        const reader = response.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''
        while (!signal.aborted) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          let boundary: RegExpExecArray | null
          while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
            const block = buffer.slice(0, boundary.index)
            buffer = buffer.slice(boundary.index + boundary[0].length)
            const parsed = parseSseBlock(block)
            if (!parsed) continue
            if (parsed.id) cursor = parsed.id
            onEvent(parsed.event, parsed.data)
          }
        }
        retry = 1000
      } catch {
        if (signal.aborted) return
      }
      if (!signal.aborted) await wait(retry)
      retry = Math.min(retry * 2, 15000)
    }
  })()
}

async function applyAuthPayload(payload: AuthSessionResponse): Promise<AuthSessionResponse> {
  setToken(payload.access_token)
  if (payload.csrf_token) setCsrfToken(payload.csrf_token)
  if (payload.refresh_token) {
    await saveNativeRefreshToken(payload.refresh_token)
  }
  return payload
}

export async function refreshAuthSession(): Promise<AuthSessionResponse | null> {
  if (refreshInFlight) return refreshInFlight
  refreshInFlight = (async () => {
    try {
      const platform = getPlatformKind()
      const nativeRefresh = platform === 'web' ? null : await loadNativeRefreshToken()
      const headers = new Headers({ Accept: 'application/json', 'Content-Type': 'application/json' })
      const csrf = getCsrfToken()
      if (csrf && !nativeRefresh) headers.set('X-ARGUS-CSRF', csrf)
      const response = await platformFetch(apiUrl('/api/v1/auth/refresh'), {
        method: 'POST',
        headers,
        credentials: 'include',
        body: JSON.stringify({
          refresh_token: nativeRefresh || '',
          client_type: platform,
        }),
      })
      if (!response.ok) {
        // A 403 from the local process guard may just mean its IPC key
        // rotated during recovery. Do not delete the persisted refresh token.
        if (response.status === 401 || (response.status === 403 && platform === 'web')) {
          setToken(null)
          setCsrfToken(null)
          await saveNativeRefreshToken(null)
        }
        return null
      }
      const data = (await response.json()) as AuthSessionResponse
      return await applyAuthPayload(data)
    } catch {
      return null
    } finally {
      refreshInFlight = null
    }
  })()
  return refreshInFlight
}

export async function fetchAuthStatus(): Promise<AuthStatusResponse> {
  return api<AuthStatusResponse>('/api/v1/auth/status')
}

export async function startGuestSession(): Promise<AuthSessionResponse> {
  const platform = getPlatformKind()
  const res = await api<AuthSessionResponse>('/api/v1/auth/guest', {
    method: 'POST',
    credentials: 'include',
    body: JSON.stringify({ client_type: platform }),
  })
  return applyAuthPayload(res)
}

export async function loginAccount(email: string, password: string): Promise<AuthSessionResponse> {
  const platform = getPlatformKind()
  const res = await api<AuthSessionResponse>('/api/v1/auth/login', {
    method: 'POST',
    credentials: 'include',
    body: JSON.stringify({ email, password, client_type: platform }),
  })
  return applyAuthPayload(res)
}

export async function registerAccount(email: string, password: string, displayName: string): Promise<AuthSessionResponse> {
  const platform = getPlatformKind()
  const res = await api<AuthSessionResponse>('/api/v1/auth/register', {
    method: 'POST',
    credentials: 'include',
    body: JSON.stringify({ email, password, display_name: displayName, client_type: platform }),
  })
  return applyAuthPayload(res)
}

export async function logoutSession(): Promise<void> {
  const platform = getPlatformKind()
  const nativeRefresh = platform === 'web' ? '' : (await loadNativeRefreshToken()) || ''
  const csrf = getCsrfToken()
  try {
    await api('/api/v1/auth/logout', {
      method: 'POST',
      credentials: 'include',
      headers: csrf ? { 'X-ARGUS-CSRF': csrf } : undefined,
      body: JSON.stringify({ refresh_token: nativeRefresh, all_sessions: true }),
    })
  } catch {
    // Always clear local credentials even if backend is offline
  } finally {
    setToken(null)
    setCsrfToken(null)
    await saveNativeRefreshToken(null)
  }
}

export async function fetchGuestSummary(): Promise<GuestSummary> {
  return api<GuestSummary>('/api/v1/auth/guest/summary')
}

export async function convertGuestAccount(payload: {
  mode: 'register' | 'login'
  email: string
  password: string
  display_name?: string
  confirm_transfer?: boolean
}): Promise<AuthSessionResponse & { preview?: boolean; summary?: GuestSummary; destination_user?: User }> {
  const platform = getPlatformKind()
  const res = await api<AuthSessionResponse & { preview?: boolean; summary?: GuestSummary; destination_user?: User }>(
    '/api/v1/auth/guest/convert',
    {
      method: 'POST',
      credentials: 'include',
      body: JSON.stringify({ ...payload, client_type: platform }),
    },
  )
  if (!res.preview && res.access_token) {
    await applyAuthPayload(res)
  }
  return res
}

export async function deleteGuestWorkspace(): Promise<{ deleted: boolean }> {
  const res = await api<{ deleted: boolean }>('/api/v1/auth/guest', {
    method: 'DELETE',
    credentials: 'include',
  })
  setToken(null)
  setCsrfToken(null)
  await saveNativeRefreshToken(null)
  return res
}

export async function api<T>(path: string, options: RequestInit = {}, _retried = false): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const platform = getPlatformKind()
  if (platform !== 'web') headers.set('X-ARGUS-Client', platform)

  let response: Response
  try {
    response = await platformFetch(apiUrl(path), { credentials: options.credentials ?? 'include', ...options, headers })
  } catch (err) {
    const connectivity = useConnectivity.getState()
    // Request cancellation is not a backend outage. Neither is a provider's
    // normal HTTP error response, which reaches the parser below.
    if (!options.signal?.aborted && connectivity.backendStatus === 'ready') {
      connectivity.setBackendStatus('unavailable', 'ARGUS did not respond. Checking the backend connection.')
    }
    throw err
  }

  const isAuthEndpoint = path.startsWith('/api/v1/auth/login')
    || path.startsWith('/api/v1/auth/register')
    || path.startsWith('/api/v1/auth/guest')
    || path.startsWith('/api/v1/auth/refresh')
  if (response.status === 401 && !_retried && !isAuthEndpoint && token) {
    const refreshed = await refreshAuthSession()
    if (refreshed?.access_token) {
      return api<T>(path, options, true)
    }
  }

  if (response.status === 204) return undefined as T
  const contentType = response.headers.get('content-type') || ''
  const data = contentType.includes('application/json') ? await response.json() : await response.text()
  if (!response.ok) {
    const message = typeof data === 'object' && data && 'detail' in data ? String((data as {detail: unknown}).detail) : `Request failed (${response.status})`
    throw new Error(message)
  }
  return data as T
}

export async function uploadInvestigationImage(file: File): Promise<UploadedImage> {
  const form = new FormData()
  form.append('file', file)
  return api<UploadedImage>('/api/v1/investigations/upload-image', { method: 'POST', body: form })
}

export async function downloadInvestigationBundle(id?: number): Promise<void> {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const path = id === undefined ? '/api/v1/investigations/export' : `/api/v1/investigations/${id}/export`
  const response = await platformFetch(apiUrl(path), { headers, cache: 'no-store', credentials: 'include' })
  if (!response.ok) {
    const contentType = response.headers.get('content-type') || ''
    const body = contentType.includes('application/json') ? await response.json() : null
    throw new Error(body?.detail || `Export failed (${response.status})`)
  }
  const blob = await response.blob()
  const filename = id === undefined
    ? `argus-investigations-${new Date().toISOString().slice(0, 10)}.json`
    : `argus-investigation-${id}.json`
  await downloadOrShareFile(blob, filename, 'application/json')
}

export async function downloadReport(id: number, format: 'pdf' | 'csv' | 'html' | 'json' | 'md', redact = false) {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const qs = redact ? '?redact=true' : ''
  const response = await platformFetch(apiUrl(`/api/v1/investigations/${id}/report.${format}${qs}`), { headers, credentials: 'include' })
  if (!response.ok) throw new Error('Could not generate report')
  const blob = await response.blob()
  await downloadOrShareFile(blob, `argus-report-${id}${redact ? '-redacted' : ''}.${format}`, response.headers.get('content-type') || 'application/octet-stream')
}
