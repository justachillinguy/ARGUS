import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Compass, ExternalLink, Layers, MapPin, ShieldAlert, Sparkles } from 'lucide-react'
import { api } from '../lib/api'
import { Card } from './ui/Card'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'

interface GeoCandidate {
  rank: number
  label: string
  lat: number | null
  lon: number | null
  radius_m: number
  country: string
  source_kind: string
  confidence: number
  probability_level: string
  probability_label: string
  signals: string[]
  contradicting_signals: string[]
  supporting_evidence_ids: number[]
  nearby_landmarks: string[]
  verification_links: Record<string, string>
}

interface Image2LocResult {
  investigation_id: number
  image_entity: { id: number; label: string; value: string; camera: string; software: string; captured_at: string } | null
  forensics: {
    has_exif_gps: boolean
    timezone_meridian_band: { offset: string; central_longitude: number; band_min_lon: number; band_max_lon: number; explanation: string } | null
    solar_chronolocation: { estimated_sun_azimuth_deg?: number; solar_elevation_deg?: number; likely_hemisphere?: string; solar_declination_deg?: number } | null
    xmp_iptc_tags: Record<string, string>
    phone_country_priors: string[]
  }
  candidates: GeoCandidate[]
  ai_suggestions: string[]
  saved_hypothesis_ids: number[]
}

export function PalantirImageGeoPanel({
  investigationId,
  imageEntities,
}: {
  investigationId: number
  imageEntities: { id: number; label: string; value: string }[]
}) {
  const qc = useQueryClient()
  const [selectedImgId, setSelectedImgId] = useState<string>(imageEntities[0] ? String(imageEntities[0].id) : '')
  const [landmark, setLandmark] = useState('')
  const [signText, setSignText] = useState('')
  const [cityHint, setCityHint] = useState('')
  const [countryHint, setCountryHint] = useState('')
  const [shadowAzimuth, setShadowAzimuth] = useState('')
  const [shadowRatio, setShadowRatio] = useState('')
  const [saveHyps, setSaveHyps] = useState(true)
  const [geoResult, setGeoResult] = useState<Image2LocResult | null>(null)

  const { data: fusion } = useQuery({
    queryKey: ['palantir-fusion', investigationId],
    queryFn: () => api<{
      disciplines: { geoint_imint_count: number; socmint_humint_count: number; cybint_techint_count: number; evidence_count: number; hypotheses_count: number; social_engagement: { platforms_extracted: number; posts: number; comments: number; reposts: number } }
      ranked_links: { id: number; source: string; relationship: string; target: string; confidence: number; probability_label: string; probability_level: string; evidence_ids: string[] }[]
      anomalies: { kind: string; severity: string; summary: string }[]
      image2location_preview: Image2LocResult
      next_best_actions: { priority: string; title: string; detail: string }[]
    }>(`/api/v1/investigations/${investigationId}/palantir-fusion`),
  })

  const runImage2Loc = useMutation({
    mutationFn: () => api<Image2LocResult>(
      `/api/v1/investigations/${investigationId}/image2location`,
      {
        method: 'POST',
        body: JSON.stringify({
          image_entity_id: selectedImgId ? Number(selectedImgId) : null,
          landmark,
          sign_text: signText,
          city_hint: cityHint,
          country_hint: countryHint,
          shadow_azimuth_deg: shadowAzimuth.trim() ? Number(shadowAzimuth) : null,
          shadow_ratio: shadowRatio.trim() ? Number(shadowRatio) : null,
          run_external_lookups: true,
          save_hypotheses: saveHyps,
        }),
      },
    ),
    onSuccess: (res) => {
      setGeoResult(res)
      qc.invalidateQueries({ queryKey: ['investigation', investigationId] })
      qc.invalidateQueries({ queryKey: ['palantir-fusion', investigationId] })
    },
  })

  const activeGeo = geoResult || fusion?.image2location_preview
  const disc = fusion?.disciplines

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    runImage2Loc.mutate()
  }

  return (
    <div className="page-stack">
      {fusion && disc && (
        <Card className="evidence-card">
          <div className="card-heading">
            <div>
              <h2><Layers size={15}/> Palantir Multi-INT OSINT Fusion Matrix</h2>
              <p>Cross-discipline correlation across GeoINT/IMINT, SocMINT (posts/likes/comments/reposts), CybINT, and chronological anomaly checks.</p>
            </div>
            <Badge className="status-running">{disc.evidence_count} evidence records</Badge>
          </div>
          <div className="row-actions" style={{ marginBottom: '12px' }}>
            <Badge>GeoINT / IMINT: {disc.geoint_imint_count}</Badge>
            <Badge>SocMINT / HUMINT: {disc.socmint_humint_count}</Badge>
            <Badge>CybINT / TechINT: {disc.cybint_techint_count}</Badge>
            <Badge>Social Posts: {disc.social_engagement.posts} · Comments: {disc.social_engagement.comments} · Reposts: {disc.social_engagement.reposts}</Badge>
            <Badge>Active Hypotheses: {disc.hypotheses_count}</Badge>
          </div>

          {fusion.anomalies.length > 0 && (
            <div className="scope-note" style={{ marginBottom: '12px', borderColor: '#6b3b44' }}>
              <span><ShieldAlert size={11}/> GEO-TEMPORAL ANOMALIES &amp; CONTRADICTIONS ({fusion.anomalies.length})</span>
              {fusion.anomalies.slice(0, 5).map((a, idx) => (
                <p key={idx}><b>[{a.severity}]</b> {a.summary}</p>
              ))}
            </div>
          )}

          {fusion.ranked_links.length > 0 && (
            <div className="rel-list">
              {fusion.ranked_links.slice(0, 6).map((lnk) => (
                <div key={lnk.id} className="rel-row">
                  <div className="rel-chain">
                    <span className="rel-node">{lnk.source}</span>
                    <span className="rel-type">{lnk.relationship}</span>
                    <span className="rel-node">{lnk.target}</span>
                    <Badge className={`prob-badge prob-${lnk.probability_level}`}>{lnk.probability_label}</Badge>
                    {lnk.evidence_ids.length > 0 && <code className="mono">{lnk.evidence_ids.join(', ')}</code>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      <Card className="evidence-card">
        <div className="card-heading">
          <div>
            <h2><Compass size={15}/> Evidence-Based Image2Location Engine</h2>
            <p>Fuse EXIF/XMP GPS, timezone meridian constraints, solar/shadow geometry, OpenStreetMap Nominatim, Wikipedia GeoSearch, and social priors with calibrated confidence.</p>
          </div>
        </div>

        <form onSubmit={onSubmit} style={{ display: 'grid', gap: '10px', marginBottom: '14px' }}>
          <div className="intel-ingest-grid">
            {imageEntities.length > 0 && (
              <select className="input" value={selectedImgId} onChange={(e) => setSelectedImgId(e.target.value)}>
                {imageEntities.map((img) => <option key={img.id} value={String(img.id)}>{img.label || img.value}</option>)}
              </select>
            )}
            <input className="input" value={landmark} onChange={(e) => setLandmark(e.target.value)} placeholder="Visible landmark / building / bridge..." />
            <input className="input" value={signText} onChange={(e) => setSignText(e.target.value)} placeholder="Street sign / shop text..." />
            <input className="input" value={cityHint} onChange={(e) => setCityHint(e.target.value)} placeholder="City / region clue..." />
            <input className="input" value={countryHint} onChange={(e) => setCountryHint(e.target.value)} placeholder="Country / script clue..." />
            <input className="input" type="number" step="0.1" min={0} max={360} value={shadowAzimuth} onChange={(e) => setShadowAzimuth(e.target.value)} placeholder="Shadow azimuth deg (0-360)" />
            <input className="input" type="number" step="0.05" min={0.05} max={30} value={shadowRatio} onChange={(e) => setShadowRatio(e.target.value)} placeholder="Shadow/Object ratio L/H" />
          </div>
          <div className="row-actions">
            <Button type="submit" size="sm" disabled={runImage2Loc.isPending}>
              <MapPin size={13}/> {runImage2Loc.isPending ? 'Correlating Geo Signals...' : 'Run Evidence-Based Image2Location'}
            </Button>
            <label className="consent-line" style={{ fontSize: '11px' }}>
              <input type="checkbox" checked={saveHyps} onChange={(e) => setSaveHyps(e.target.checked)} />
              <span>Persist candidates as active geo hypotheses</span>
            </label>
          </div>
        </form>

        {activeGeo && (
          <div className="page-stack" style={{ gap: '12px' }}>
            <div className="row-actions">
              <Badge className={activeGeo.forensics.has_exif_gps ? 'status-completed' : 'status-warning'}>
                {activeGeo.forensics.has_exif_gps ? 'EXIF GPS Present' : 'EXIF GPS Stripped / Absent'}
              </Badge>
              {activeGeo.forensics.timezone_meridian_band && (
                <Badge>EXIF TZ {activeGeo.forensics.timezone_meridian_band.offset} (~{activeGeo.forensics.timezone_meridian_band.central_longitude}° lon)</Badge>
              )}
              {activeGeo.forensics.solar_chronolocation?.estimated_sun_azimuth_deg != null && (
                <Badge>Sun Azimuth ~{activeGeo.forensics.solar_chronolocation.estimated_sun_azimuth_deg}°</Badge>
              )}
              {activeGeo.forensics.phone_country_priors.map((p, i) => <Badge key={i}>{p}</Badge>)}
            </div>

            {activeGeo.candidates.length > 0 ? (
              <div className="social-feed-grid">
                {activeGeo.candidates.map((cand) => (
                  <div key={`${cand.rank}-${cand.label}`} className="social-platform-card">
                    <div className="social-platform-head">
                      <div>
                        <b>#{cand.rank} {cand.label}</b>
                        {cand.lat != null && cand.lon != null && (
                          <small className="mono">{cand.lat}, {cand.lon} (±{cand.radius_m}m)</small>
                        )}
                      </div>
                      <Badge className={`prob-badge prob-${cand.probability_level}`}>{cand.probability_label}</Badge>
                    </div>
                    <div className="row-actions">
                      {cand.supporting_evidence_ids.map((eid) => <code key={eid} className="mono">E{eid}</code>)}
                      {cand.nearby_landmarks.slice(0, 3).map((lm) => <Badge key={lm}>{lm}</Badge>)}
                    </div>
                    <ul className="guide-steps" style={{ margin: 0 }}>
                      {cand.signals.map((s, idx) => <li key={idx}>{s}</li>)}
                    </ul>
                    {cand.contradicting_signals.length > 0 && (
                      <div className="drilldown-warn">{cand.contradicting_signals.join(' ')}</div>
                    )}
                    <div className="row-actions">
                      {Object.entries(cand.verification_links).map(([name, url]) => (
                        <a key={name} className="mini-link" href={url} target="_blank" rel="noreferrer">
                          {name.replace(/_/g, ' ')} <ExternalLink size={9}/>
                        </a>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="muted-copy">No coordinate candidates yet. Supply a visible landmark, sign text, city/country clue, or shadow direction above and run Image2Location.</div>
            )}

            {activeGeo.ai_suggestions.length > 0 && (
              <div className="scope-note">
                <span><Sparkles size={11}/> AI NEXT-STEP GEOLOCATION SUGGESTIONS (ADVISORY ONLY)</span>
                {activeGeo.ai_suggestions.map((sug, i) => <p key={i}>• {sug}</p>)}
              </div>
            )}
          </div>
        )}
      </Card>
    </div>
  )
}
