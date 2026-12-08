export type User = { id: number; email: string; display_name: string; role: string; must_change_password?: boolean }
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

const API_BASE = import.meta.env.VITE_API_BASE || ''
const TOKEN_KEY = 'argus_session_token'
export const getToken = () => sessionStorage.getItem(TOKEN_KEY)
export const setToken = (token: string | null) => token ? sessionStorage.setItem(TOKEN_KEY, token) : sessionStorage.removeItem(TOKEN_KEY)

export function mediaUrl(targetOrFilename: string): string {
  const filename = targetOrFilename.replace(/^upload:\/\//, '').replace(/^\/api\/v1\/media\//, '')
  const token = getToken() || ''
  return `${API_BASE}/api/v1/media/${encodeURIComponent(filename)}?token=${encodeURIComponent(token)}`
}

export function investigationEventsUrl(id: number): string {
  const token = getToken() || ''
  return `${API_BASE}/api/v1/investigations/${id}/events?token=${encodeURIComponent(token)}`
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers })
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
  const response = await fetch(`${API_BASE}${path}`, { headers, cache: 'no-store' })
  if (!response.ok) {
    const contentType = response.headers.get('content-type') || ''
    const body = contentType.includes('application/json') ? await response.json() : null
    throw new Error(body?.detail || `Export failed (${response.status})`)
  }
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = id === undefined
    ? `argus-investigations-${new Date().toISOString().slice(0, 10)}.json`
    : `argus-investigation-${id}.json`
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export async function downloadReport(id: number, format: 'pdf' | 'csv' | 'html' | 'json' | 'md', redact = false) {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const qs = redact ? '?redact=true' : ''
  const response = await fetch(`${API_BASE}/api/v1/investigations/${id}/report.${format}${qs}`, { headers })
  if (!response.ok) throw new Error('Could not generate report')
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `argus-report-${id}${redact ? '-redacted' : ''}.${format}`
  link.click()
  URL.revokeObjectURL(url)
}
