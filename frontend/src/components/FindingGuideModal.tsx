import { useQuery } from '@tanstack/react-query'
import { ExternalLink, SearchCheck, ShieldAlert, Terminal, X } from 'lucide-react'
import { api } from '../lib/api'
import { Badge } from './ui/Badge'

const probClass: Record<string, string> = {
  confirmed: 'prob-confirmed',
  high: 'prob-high',
  moderate: 'prob-moderate',
  low: 'prob-low',
  unlikely: 'prob-unlikely',
}

export function FindingGuideModal({
  investigationId,
  entityId,
  onClose,
}: {
  investigationId: number
  entityId: number
  onClose: () => void
}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['entity-drilldown', investigationId, entityId],
    queryFn: () => api<any>(`/api/v1/investigations/${investigationId}/entities/${entityId}`),
    enabled: !!investigationId && !!entityId,
  })

  const ent = data?.entity
  const guide = data?.how_to_find
  const edata = ent?.data || {}
  const remediation = edata.remediation

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card guide-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-heading">
          <div>
            <div className="eyebrow">HOW TO FIND & VERIFY THIS FINDING</div>
            <h2>{ent ? `${ent.type.toUpperCase()}: ${ent.label || ent.value}` : 'Loading finding...'}</h2>
            {ent && <p className="mono">{ent.value}</p>}
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={18}/></button>
        </div>

        {isLoading && <div className="loading-state">Loading discovery guide...</div>}
        {error && <div className="error-message">{(error as Error).message}</div>}

        {ent && guide && (
          <div className="guide-body">
            <div className="guide-prob-box">
              <Badge className={probClass[ent.probability_level || 'moderate'] || 'prob-moderate'}>
                {ent.probability_label || `${Math.round((ent.confidence || 0) * 100)}%`}
              </Badge>
              <div className="guide-factors">
                {(ent.probability_factors || []).map((f: string, idx: number) => (
                  <small key={idx}>• {f}</small>
                ))}
              </div>
            </div>

            <div className="guide-section">
              <b><SearchCheck size={14}/> How ARGUS found this & how to verify it yourself</b>
              <ol className="guide-steps">
                {(guide.steps || []).map((s: string, idx: number) => <li key={idx}>{s}</li>)}
              </ol>
              {guide.discovered_by_modules?.length > 0 && (
                <small className="muted">Collectors: <code>{guide.discovered_by_modules.join(', ')}</code></small>
              )}
            </div>

            {guide.verification_links?.length > 0 && (
              <div className="guide-section">
                <b>Direct public verification links</b>
                <div className="pivot-chips">
                  {guide.verification_links.map((lnk: { label: string; url: string }, idx: number) => (
                    <a key={idx} href={lnk.url} target="_blank" rel="noreferrer" className="pivot-btn">
                      {lnk.label} <ExternalLink size={11}/>
                    </a>
                  ))}
                </div>
              </div>
            )}

            {guide.commands?.length > 0 && (
              <div className="guide-section">
                <b><Terminal size={13}/> CLI verification commands</b>
                <pre className="guide-code">{guide.commands.join('\n')}</pre>
              </div>
            )}

            {ent.type === 'ip' && edata.breach_status === 'non_applicable' && (
              <div className="guide-section">
                <b>Breach Attribution: Non-Applicable (Google Public IP)</b>
                <p className="muted" style={{margin: 0, fontSize: '11px', lineHeight: 1.5}}>
                  This public IP address is attributed to Google infrastructure (such as Google Public DNS or Google LLC / Google Cloud shared endpoints). Breach exposure reporting is marked Non-Applicable so shared Google endpoints are not falsely classified as personal/host breaches.
                </p>
                {Array.isArray(edata.reasons) && edata.reasons.length > 0 && (
                  <small className="muted">{(edata.reasons as string[]).join(' · ')}</small>
                )}
              </div>
            )}

            {ent.type === 'breach' && (
              <div className="guide-section breach-box">
                <b><ShieldAlert size={14}/> Full public breach details & removal steps</b>
                <div className="breach-kv-grid">
                  {edata.provider && <span><b>Provider:</b> {String(edata.provider)}</span>}
                  {edata.date && <span><b>Breach Date:</b> {String(edata.date)}</span>}
                  {edata.domain && <span><b>Domain:</b> {String(edata.domain)}</span>}
                  {edata.industry && <span><b>Industry:</b> {String(edata.industry)}</span>}
                  {(edata.xposed_records || edata.pwn_count) && <span><b>Records:</b> {Number(edata.xposed_records || edata.pwn_count).toLocaleString()}</span>}
                  {edata.password_risk && <span><b>Password Risk:</b> {String(edata.password_risk)}</span>}
                  {edata.stealer_family && <span><b>Stealer Family:</b> {String(edata.stealer_family)}</span>}
                  {edata.os && <span><b>OS:</b> {String(edata.os)}</span>}
                  {edata.computer_name && <span><b>Host:</b> {String(edata.computer_name)}</span>}
                </div>
                {edata.details && <p className="breach-desc">{String(edata.details)}</p>}
                {Array.isArray(edata.data_classes) && edata.data_classes.length > 0 && (
                  <small><b>Exposed data classes:</b> {(edata.data_classes as string[]).join(', ')}</small>
                )}
                {Array.isArray(edata.top_logins) && edata.top_logins.length > 0 && (
                  <small><b>Observed logins:</b> {(edata.top_logins as string[]).join(', ')}</small>
                )}
                {remediation && (
                  <div className="remediation-block">
                    <b>How to remediate & request removal ({remediation.severity})</b>
                    <ul>
                      {(remediation.immediate_actions || []).map((a: string, i: number) => <li key={i}>{a}</li>)}
                    </ul>
                    {(remediation.removal_channels || []).map((ch: any, i: number) => (
                      <div key={i} className="removal-row">
                        <a href={ch.url} target="_blank" rel="noreferrer" className="mini-link">{ch.target} <ExternalLink size={10}/></a>
                        <small>{ch.action}</small>
                      </div>
                    ))}
                    <small className="muted">{remediation.reality_note}</small>
                  </div>
                )}
              </div>
            )}

            {guide.evidence_trail?.length > 0 && (
              <div className="guide-section">
                <b>Recorded evidence trail ({guide.evidence_trail.length})</b>
                <div className="run-list">
                  {guide.evidence_trail.map((ev: any) => (
                    <div key={ev.id} className="run-item">
                      <div>
                        <b>E{ev.id} · {ev.source_name}</b>
                        <small>{ev.module_id} · {ev.verification_status} · SHA256 {String(ev.evidence_hash || '').slice(0, 14)}...</small>
                      </div>
                      {ev.source_url && ev.source_url.startsWith('http') && (
                        <a href={ev.source_url} target="_blank" rel="noreferrer" className="mini-link">Source <ExternalLink size={10}/></a>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
