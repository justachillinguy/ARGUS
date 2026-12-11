import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, Clock, Compass, ExternalLink, FileSearch, Globe2, HelpCircle,
  MapPin, Phone, RefreshCw, ShieldAlert, Sparkles,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, MapArea, MapIntelligenceResponse } from '../lib/api'
import { Card } from './ui/Card'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { EmptyState } from './EmptyState'

const ArgusWorldMap = lazy(() =>
  import('./ArgusWorldMap').then((mod) => ({ default: mod.ArgusWorldMap })),
)

function confidenceBadgeClass(level: string): string {
  if (level === 'very_strong') return 'status-completed'
  if (level === 'strong') return 'status-running'
  if (level === 'moderate') return 'status-warning'
  return 'status-failed'
}

export function MapIntelligenceWorkspace({
  investigationId,
}: {
  investigationId: number
}) {
  const qc = useQueryClient()
  const [confidenceFilter, setConfidenceFilter] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [entityFilter, setEntityFilter] = useState('')
  const [precisionFilter, setPrecisionFilter] = useState('')
  const [verificationFilter, setVerificationFilter] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [timeFrom, setTimeFrom] = useState('')
  const [timeTo, setTimeTo] = useState('')
  const [selectedAreaId, setSelectedAreaId] = useState<string | null>(null)
  const [aiBriefing, setAiBriefing] = useState<{ provider: string; ai_narrative: string } | null>(null)

  const queryString = useMemo(() => {
    const params = new URLSearchParams()
    if (confidenceFilter) params.set('confidence_level', confidenceFilter)
    if (sourceFilter) params.set('source_module', sourceFilter)
    if (entityFilter) params.set('entity_id', entityFilter)
    if (precisionFilter) params.set('precision_level', precisionFilter)
    if (verificationFilter) params.set('verification', verificationFilter)
    if (roleFilter) params.set('location_role', roleFilter)
    if (timeFrom) params.set('time_from', timeFrom)
    if (timeTo) params.set('time_to', timeTo)
    const qs = params.toString()
    return qs ? `?${qs}` : ''
  }, [confidenceFilter, sourceFilter, entityFilter, precisionFilter, verificationFilter, roleFilter, timeFrom, timeTo])

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['map-intelligence', investigationId, queryString],
    queryFn: () => api<MapIntelligenceResponse>(`/api/v1/investigations/${investigationId}/map${queryString}`),
    enabled: Number.isFinite(investigationId) && investigationId > 0,
    placeholderData: keepPreviousData,
  })

  const geocodeMut = useMutation({
    mutationFn: () =>
      api<{ attempted: number; resolved_count: number }>(`/api/v1/investigations/${investigationId}/map/geocode`, {
        method: 'POST',
        body: JSON.stringify({ max_lookups: 5 }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['map-intelligence', investigationId] })
    },
  })

  const aiSummaryMut = useMutation({
    mutationFn: () =>
      api<{ provider: string; ai_narrative: string }>(`/api/v1/investigations/${investigationId}/map/summary`, {
        method: 'POST',
      }),
    onSuccess: (res) => setAiBriefing(res),
  })

  useEffect(() => {
    setSelectedAreaId((prev) => {
      if (!data?.areas?.length) return null
      if (prev && data.areas.some((a) => a.area_id === prev)) return prev
      return data.areas[0].area_id
    })
  }, [data?.areas])

  const selectedArea: MapArea | null = useMemo(() => {
    if (!data?.areas?.length) return null
    return data.areas.find((a) => a.area_id === selectedAreaId) || data.areas[0]
  }, [data?.areas, selectedAreaId])

  const clearFilters = () => {
    setConfidenceFilter('')
    setSourceFilter('')
    setEntityFilter('')
    setPrecisionFilter('')
    setVerificationFilter('')
    setRoleFilter('')
    setTimeFrom('')
    setTimeTo('')
  }

  if (isLoading) {
    return (
      <Card>
        <div className="empty-inline">Loading Map Intelligence &amp; corroborating geographic evidence...</div>
      </Card>
    )
  }

  if (error || !data) {
    return (
      <Card>
        <div className="error-message" role="alert">
          {error instanceof Error ? error.message : 'Unable to load Map Intelligence for this investigation.'}
        </div>
        <Button size="sm" variant="secondary" onClick={() => refetch()}>
          <RefreshCw size={13} /> Retry
        </Button>
      </Card>
    )
  }

  const m = data.summary_metrics
  const summary = data.intelligence_summary

  return (
    <div className="page-stack map-intel-root">
      {/* Top 7 Investigation Geographic Summary Metrics */}
      <div className="map-metrics-grid" aria-label="Geographic intelligence metrics">
        <div className="brief-cell">
          <span>Observations</span>
          <b>{m.total_observations}</b>
          <small>{m.mapped_observations} mapped · {m.collapsed_duplicates_count} dups collapsed</small>
        </div>
        <div className="brief-cell">
          <span>Unique Areas</span>
          <b>{m.unique_areas}</b>
          <small>{m.mapped_areas} with coordinates</small>
        </div>
        <div className="brief-cell">
          <span>Independent Sources</span>
          <b>{m.independent_sources}</b>
          <small>distinct source families</small>
        </div>
        <div className="brief-cell">
          <span>Strongest Location</span>
          <b>{m.strongest_location ? m.strongest_location.label : 'None yet'}</b>
          <small>{m.strongest_location ? m.strongest_location.confidence_label : 'Run collectors to populate'}</small>
        </div>
        <div className="brief-cell">
          <span>Avg Evidence Support</span>
          <b>{m.average_support_score} / 100</b>
          <small>heuristic support score</small>
        </div>
        <div className="brief-cell">
          <span>Contradictory Signals</span>
          <b>{m.contradictory_observations}</b>
          <small>{summary.contradictions_count} conflicted area(s)</small>
        </div>
        <div className="brief-cell">
          <span>Unmapped Findings</span>
          <b>{m.unmapped_findings_count}</b>
          <small>{m.telecom_context_count} telecom note(s)</small>
        </div>
      </div>

      {/* GEOGRAPHIC INTELLIGENCE SUMMARY */}
      <Card className="ai-brief-card">
        <div className="card-heading">
          <div>
            <h2><Compass size={16} /> {summary.title}</h2>
            <p>{summary.hypothesis_notice}</p>
          </div>
          <div className="row-actions">
            <p className="map-score-note">{data.score_methodology_note}</p>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => aiSummaryMut.mutate()}
              disabled={aiSummaryMut.isPending}
            >
              <Sparkles size={13} /> {aiSummaryMut.isPending ? 'Generating briefing...' : 'AI Geo Briefing'}
            </Button>
          </div>
        </div>

        <p className="map-summary-narrative">{aiBriefing ? aiBriefing.ai_narrative : summary.narrative}</p>
        {aiBriefing && (
          <small className="muted">Briefing provider: {aiBriefing.provider} · Deterministic scores remain independent of AI.</small>
        )}

        <div className="map-summary-columns">
          <div>
            <b>Strongest Corroborated Areas</b>
            {summary.strongest_regions.length > 0 ? (
              <ul className="guide-steps">
                {summary.strongest_regions.map((reg) => (
                  <li key={reg.area_id}>
                    <b>{reg.label}</b> — {reg.confidence_label} ({reg.independent_sources} independent sources). {reg.relevance}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted-copy">No corroborated geographic areas yet.</p>
            )}
          </div>
          <div>
            <b>Limitations, Approximations &amp; Next Steps</b>
            <ul className="guide-steps">
              {summary.approximate_observations_count > 0 && (
                <li>{summary.approximate_observations_count} observation(s) are approximate (IP geolocation or broad profile claims) and weighted below verified/direct records.</li>
              )}
              {summary.contradictions_count > 0 && (
                <li>{summary.contradictions_count} area(s) have conflicting geographic observations in compatible timeframes.</li>
              )}
              {summary.next_verification_steps.map((step, idx) => (
                <li key={idx}>{step}</li>
              ))}
            </ul>
          </div>
        </div>
      </Card>

      {/* Filters */}
      <Card className="map-filter-card">
        <div className="card-heading">
          <div>
            <h2>Intelligence Filters</h2>
            <p>Filter by heuristic support band, source module, entity, precision, verification status, role, or timeframe.</p>
          </div>
          <Button size="sm" variant="ghost" onClick={clearFilters}>Reset filters</Button>
        </div>
        <div className="map-filter-grid">
          <select className="input" aria-label="Confidence filter" value={confidenceFilter} onChange={(e) => setConfidenceFilter(e.target.value)}>
            <option value="">All confidence levels</option>
            <option value="very_strong">Very strong (80–100)</option>
            <option value="strong">Strong (60–79)</option>
            <option value="moderate">Moderate (30–59)</option>
            <option value="weak">Weak (0–29)</option>
          </select>
          <select className="input" aria-label="Source filter" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
            <option value="">All sources</option>
            {data.available_filters.sources.map((src) => (
              <option key={src} value={src}>{src}</option>
            ))}
          </select>
          <select className="input" aria-label="Entity filter" value={entityFilter} onChange={(e) => setEntityFilter(e.target.value)}>
            <option value="">All entities</option>
            {data.available_filters.entities.map((ent) => (
              <option key={ent.id} value={String(ent.id)}>{ent.type}: {ent.label}</option>
            ))}
          </select>
          <select className="input" aria-label="Precision filter" value={precisionFilter} onChange={(e) => setPrecisionFilter(e.target.value)}>
            <option value="">All precision levels</option>
            {data.available_filters.precision_levels.map((p) => (
              <option key={p} value={p}>{p.replace(/_/g, ' ')}</option>
            ))}
          </select>
          <select className="input" aria-label="Verification filter" value={verificationFilter} onChange={(e) => setVerificationFilter(e.target.value)}>
            <option value="">Verified &amp; inferred</option>
            <option value="verified_direct">Verified / direct only</option>
            <option value="inferred">Inferred / third-party only</option>
          </select>
          <select className="input" aria-label="Role filter" value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}>
            <option value="">All location roles</option>
            {data.available_filters.location_roles.map((r) => (
              <option key={r} value={r}>{r.replace(/_/g, ' ')}</option>
            ))}
          </select>
          <input className="input" type="date" aria-label="Timeline from" value={timeFrom} onChange={(e) => setTimeFrom(e.target.value)} title="Observation from date" />
          <input className="input" type="date" aria-label="Timeline to" value={timeTo} onChange={(e) => setTimeTo(e.target.value)} title="Observation to date" />
        </div>
      </Card>

      {/* Main Split: Interactive Map + Selected Location Intelligence Panel */}
      {data.observations.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Globe2 size={24} />}
            title="No geographic intelligence yet"
            description="No geographic findings matched the current filters or investigation records. Run IP geolocation, image EXIF metadata, domain RDAP/TLS, or GitHub/social modules to populate geospatial evidence."
            action={<Link className="text-link" to={`/investigations/${investigationId}`}>Open investigation workspace</Link>}
          />
        </Card>
      ) : (
        <div className="map-main-split">
          <Card className="map-canvas-card">
            <Suspense fallback={<div className="empty-inline">Loading interactive Leaflet map...</div>}>
              <ArgusWorldMap
                areas={data.areas}
                clusters={data.clusters}
                heatmapPoints={data.heatmap_points}
                observations={data.observations}
                selectedAreaId={selectedArea?.area_id || null}
                onSelectArea={setSelectedAreaId}
                mapConfig={data.map_config}
              />
            </Suspense>
          </Card>

          <Card className="map-inspector-card" aria-label="Selected location intelligence">
            {selectedArea ? (
              <div className="page-stack" style={{ gap: '12px' }}>
                <div className="card-heading">
                  <div>
                    <h2><MapPin size={15} /> {selectedArea.label}</h2>
                    <p>
                      {selectedArea.lat != null && selectedArea.lon != null
                        ? `${selectedArea.lat}, ${selectedArea.lon}`
                        : 'No verified coordinates'} · Precision: {selectedArea.precision_level.replace(/_/g, ' ')}
                      {selectedArea.accuracy_radius_m ? ` (±${Math.round(selectedArea.accuracy_radius_m / 1000) >= 1 ? `${(selectedArea.accuracy_radius_m / 1000).toFixed(1)}km` : `${selectedArea.accuracy_radius_m}m`})` : ''}
                    </p>
                  </div>
                  <Badge className={confidenceBadgeClass(selectedArea.confidence_level)}>
                    {selectedArea.confidence_label}
                  </Badge>
                </div>

                <div className="row-actions">
                  <Badge>{selectedArea.independent_source_count} independent source(s)</Badge>
                  <Badge>{selectedArea.total_observation_count} observation(s)</Badge>
                  {selectedArea.collapsed_duplicate_count > 0 && (
                    <Badge>{selectedArea.collapsed_duplicate_count} duplicate(s) collapsed</Badge>
                  )}
                  {selectedArea.is_historical_only && <Badge className="status-warning">Historical only</Badge>}
                  {selectedArea.has_contradiction && <Badge className="status-failed">Conflict detected</Badge>}
                </div>

                <div className="scope-note">
                  <span>CONFIDENCE CALCULATION EXPLANATION</span>
                  <p>{selectedArea.score_explanation}</p>
                  <p className="mono" style={{ fontSize: '10px', marginTop: '4px' }}>
                    Raw support: {selectedArea.score_breakdown.raw_support} · Penalty: -{selectedArea.score_breakdown.contradiction_penalty} · Final: {selectedArea.score_breakdown.final_score}/100
                  </p>
                </div>

                {selectedArea.entities.length > 0 && (
                  <div>
                    <b className="map-subhead">Related Entities</b>
                    <div className="row-actions" style={{ marginTop: '6px' }}>
                      {selectedArea.entities.map((ent) => (
                        <Badge key={ent.entity_id}>{ent.type}: {ent.label}</Badge>
                      ))}
                    </div>
                  </div>
                )}

                <div>
                  <b className="map-subhead">Supporting Observations ({selectedArea.observations.length})</b>
                  <div className="map-obs-list">
                    {selectedArea.observations.map((obs) => (
                      <div key={obs.observation_id} className="intel-panel-card">
                        <div className="card-heading">
                          <div>
                            <b>{obs.source_name}</b>
                            <small>
                              {obs.location_role_label} · {obs.is_direct ? 'Direct' : 'Inferred / 3rd-party'} · weight {obs.weight_breakdown.evidence_weight}
                            </small>
                          </div>
                          <div className="row-actions">
                            {obs.is_historical && <Badge className="status-warning">Historical</Badge>}
                            {obs.evidence_id && (
                              <Link
                                className="mini-link"
                                to={`/investigations/${investigationId}?tab=evidence&evidenceId=${obs.evidence_id}`}
                              >
                                Evidence E{obs.evidence_id} <FileSearch size={11} />
                              </Link>
                            )}
                          </div>
                        </div>
                        <small className="muted">
                          Observed: {obs.observation_timestamp ? new Date(obs.observation_timestamp).toLocaleString() : 'unknown'} ·
                          Collected: {obs.collection_timestamp ? new Date(obs.collection_timestamp).toLocaleString() : 'unknown'} ·
                          Group: <code>{obs.source_independence_group}</code>
                        </small>
                        {obs.source_url && (
                          <a className="mini-link" href={obs.source_url} target="_blank" rel="noreferrer">
                            Source URL <ExternalLink size={10} />
                          </a>
                        )}
                      </div>
                    ))}
                  </div>
                </div>

                {selectedArea.contradicting_observations.length > 0 && (
                  <div className="drilldown-warn">
                    <b><ShieldAlert size={13} /> Contradictory Locations ({selectedArea.contradicting_observations.length})</b>
                    <ul className="guide-steps" style={{ marginTop: '6px' }}>
                      {selectedArea.contradicting_observations.map((co) => (
                        <li key={co.observation_id}>
                          {co.location_description} ({co.source_name}{co.evidence_id ? ` · E${co.evidence_id}` : ''})
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <div className="empty-inline">Select a marker or ranked geographic area to inspect provenance and scoring.</div>
            )}
          </Card>
        </div>
      )}

      {/* Ranked Geographical Areas + Temporal Timeline */}
      <div className="map-secondary-grid">
        <Card>
          <div className="card-heading">
            <div>
              <h2>Ranked Geographical Areas ({data.areas.length})</h2>
              <p>Ordered by evidence support score and independent source corroboration.</p>
            </div>
          </div>
          {data.areas.length > 0 ? (
            <div className="map-area-list">
              {data.areas.map((area, idx) => (
                <button
                  key={area.area_id}
                  type="button"
                  className={`map-area-row ${selectedArea?.area_id === area.area_id ? 'active' : ''}`}
                  onClick={() => setSelectedAreaId(area.area_id)}
                >
                  <div>
                    <b>#{idx + 1} {area.label}</b>
                    <small>
                      {area.independent_source_count} independent source(s) · {area.precision_level.replace(/_/g, ' ')}
                      {area.has_contradiction ? ' · Conflict' : ''}
                      {area.lat == null ? ' · Unmapped' : ''}
                    </small>
                  </div>
                  <Badge className={confidenceBadgeClass(area.confidence_level)}>{area.confidence_label}</Badge>
                </button>
              ))}
            </div>
          ) : (
            <div className="empty-inline">No ranked areas yet.</div>
          )}
        </Card>

        <Card>
          <div className="card-heading">
            <div>
              <h2><Clock size={15} /> Temporal Geographic Intelligence</h2>
              <p>Distinguishes historical records ({data.timeline.historical_count}) from recent signals ({data.timeline.recent_count}).</p>
            </div>
          </div>
          {data.timeline.shifts.length > 0 && (
            <div className="scope-note" style={{ marginBottom: '10px' }}>
              <span>LOCATION SHIFTS OVER TIME ({data.timeline.shifts.length})</span>
              {data.timeline.shifts.map((sh, i) => (
                <p key={i}>
                  {sh.from_location} ({sh.from_timestamp.slice(0, 10)}) → {sh.to_location} ({sh.to_timestamp.slice(0, 10)}) — {sh.note}
                </p>
              ))}
            </div>
          )}
          {data.timeline.events.length > 0 ? (
            <div className="run-list">
              {data.timeline.events.slice(0, 15).map((ev) => (
                <div key={ev.observation_id} className="run-item">
                  <div className="run-main">
                    <b>{ev.location_description}</b>
                    <small>{ev.source_name} · {ev.location_role.replace(/_/g, ' ')}</small>
                  </div>
                  <div className="row-actions">
                    {ev.is_historical && <Badge className="status-warning">Historical</Badge>}
                    {ev.is_contradicted && <Badge className="status-failed">Conflict</Badge>}
                    <small className="muted">{ev.timestamp.slice(0, 10)}</small>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-inline">No timestamped geographic events recorded yet.</div>
          )}
        </Card>
      </div>

      {/* Unmapped Findings & Separate Telecom Context */}
      <div className="map-secondary-grid">
        <Card>
          <div className="card-heading">
            <div>
              <h2><HelpCircle size={15} /> Unmapped Findings ({data.unmapped_findings.length})</h2>
              <p>Geographic references without verified coordinates (coordinates are never invented).</p>
            </div>
            {data.unmapped_findings.length > 0 && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => geocodeMut.mutate()}
                disabled={geocodeMut.isPending}
              >
                <MapPin size={13} /> {geocodeMut.isPending ? 'Geocoding...' : 'Geocode via Nominatim'}
              </Button>
            )}
          </div>
          {geocodeMut.data && (
            <div className="scope-note" style={{ marginBottom: '10px' }}>
              <span>NOMINATIM GEOCODING RESULT</span>
              <p>Attempted {geocodeMut.data.attempted} place(s), resolved {geocodeMut.data.resolved_count} with cached coordinates.</p>
            </div>
          )}
          {data.unmapped_findings.length > 0 ? (
            <div className="run-list">
              {data.unmapped_findings.map((u) => (
                <div key={u.observation_id} className="run-item">
                  <div className="run-main">
                    <b>{u.location_description}</b>
                    <small>{u.source_name} · {u.precision_level} · {u.location_role_label}</small>
                  </div>
                  {u.evidence_id && (
                    <Link className="mini-link" to={`/investigations/${investigationId}?tab=evidence&evidenceId=${u.evidence_id}`}>
                      E{u.evidence_id} <FileSearch size={10} />
                    </Link>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-inline">All extracted geographic findings have coordinates or no unmapped places exist.</div>
          )}
        </Card>

        <Card>
          <div className="card-heading">
            <div>
              <h2><Phone size={15} /> Telecommunications Numbering Context ({data.telecom_context.length})</h2>
              <p>Shown separately as country/regional numbering-plan context only — never plotted as subscriber physical location.</p>
            </div>
          </div>
          {data.telecom_context.length > 0 ? (
            <div className="run-list">
              {data.telecom_context.map((tc, idx) => (
                <div key={idx} className="intel-panel-card">
                  <div className="card-heading">
                    <b>{tc.numbering_region || tc.region_code}</b>
                    <Badge className="status-warning">Not a physical location marker</Badge>
                  </div>
                  <small className="muted">
                    {tc.phone ? `Number: ${tc.phone} · ` : ''}Region: {tc.region_code || 'n/a'}
                    {tc.timezones.length > 0 ? ` · Timezones: ${tc.timezones.join(', ')}` : ''}
                  </small>
                  <p style={{ marginTop: '6px', fontSize: '11px' }}><AlertTriangle size={11} /> {tc.limitation}</p>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-inline">No phone numbering-plan context in this investigation.</div>
          )}
        </Card>
      </div>
    </div>
  )
}
