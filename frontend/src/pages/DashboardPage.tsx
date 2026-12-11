import { usesEmbeddedAndroidBackend } from '../lib/platform'
import { canRunExistingInvestigation } from '../lib/runtimeCapabilities'
import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, ArrowRight, ArrowUpRight, Bot, Boxes, CircleAlert,
  Fingerprint, GitCompare, Globe2, HelpCircle, Lightbulb, Plus, Radar, ShieldCheck, Sparkles, X,
} from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, Investigation, TargetType } from '../lib/api'
import { StatCard } from '../components/StatCard'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { EmptyState } from '../components/EmptyState'

const statusClass: Record<string, string> = {
  running: 'status-running', pending: 'status-pending', queued: 'status-pending', recovering: 'status-warning', paused: 'status-warning',
  completed: 'status-completed', partially_completed: 'status-warning', failed: 'status-failed', cancelled: 'status-muted',
}

export function DashboardPage() {
  const canRunInvestigation = canRunExistingInvestigation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [quickTarget, setQuickTarget] = useState('')
  const [quickError, setQuickError] = useState('')
  const [showOnboarding, setShowOnboarding] = useState(() => {
    try { return localStorage.getItem('argus_hide_onboarding') !== '1' } catch { return true }
  })

  const { data: stats, isLoading, isError } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<any>('/api/v1/dashboard'),
    refetchInterval: 8000,
  })
  const { data: investigations } = useQuery({
    queryKey: ['investigations'],
    queryFn: () => api<{ items: Investigation[] }>('/api/v1/investigations'),
  })

  const quickLaunch = useMutation({
    mutationFn: async (raw: string) => {
      const detected = await api<{ target_type: TargetType; normalized: string; ambiguous?: boolean }>(`/api/v1/targets/detect?q=${encodeURIComponent(raw)}`)
      if (detected.target_type === 'email' || detected.ambiguous) {
        return { redirectOnly: true as const, targetType: detected.target_type, normalized: detected.normalized }
      }
      const created = await api<Investigation>('/api/v1/investigations', {
        method: 'POST',
        body: JSON.stringify({
          title: `${detected.target_type.toUpperCase()} OSINT: ${detected.normalized}`,
          description: 'Created from Dashboard quick investigation launcher.',
          target_type: detected.target_type,
          target: detected.normalized,
          mode: canRunInvestigation ? 'standard' : 'manual',
          ...(canRunInvestigation ? {} : { ai_mode: 'manual' }),
          authorization_confirmed: true,
        }),
      })
      if (canRunInvestigation) await api(`/api/v1/investigations/${created.id}/run`, {
        method: 'POST',
        body: JSON.stringify({ mode: 'standard' }),
      })
      return { redirectOnly: false as const, id: created.id }
    },
    onSuccess: (res) => {
      setQuickError('')
      setQuickTarget('')
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      if (res.redirectOnly) {
        navigate(`/investigations?new=1&targetType=${encodeURIComponent(res.targetType)}&target=${encodeURIComponent(res.normalized)}`)
      } else {
        navigate(`/investigations/${res.id}`)
      }
    },
    onError: (err: Error) => setQuickError(err.message || 'Could not launch investigation'),
  })

  const submitQuick = (event: FormEvent) => {
    event.preventDefault()
    const trimmed = quickTarget.trim()
    if (trimmed.length < 2) return
    setQuickError('')
    quickLaunch.mutate(trimmed)
  }

  const dismissOnboarding = () => {
    setShowOnboarding(false)
    try { localStorage.setItem('argus_hide_onboarding', '1') } catch { /* ignore */ }
  }

  const failedRuns: any[] = stats?.recent_failed_runs || []
  const recentFindings: any[] = stats?.recent_findings || []
  const pendingResolutions: any[] = stats?.pending_resolution_items || []
  const recentChanges: any[] = stats?.recent_graph_changes || []
  const agentPrompts: any[] = stats?.agent_activity?.recent_prompts || []
  const sourceSummary = stats?.source_summary || {}
  const activeCount = stats?.active_investigations ?? 0

  return <div className="page-stack">
    <div className="page-heading">
      <div>
        <div className="eyebrow">{new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).toUpperCase()}</div>
        <h1>Intelligence overview</h1>
        <p>Live operational telemetry across investigations, evidence provenance, entity graphs, agent tasks, and collector availability.</p>
      </div>
      <div className="workspace-actions">
        {!showOnboarding && (
          <Button variant="ghost" size="sm" onClick={() => setShowOnboarding(true)} title="Show beginner guide">
            <HelpCircle size={14} /> Guide
          </Button>
        )}
        <Link to="/investigations?new=1"><Button><Plus size={16} /> New investigation</Button></Link>
      </div>
    </div>

    <Card className="omni-card">
      <form className="omni-form" onSubmit={submitQuick}>
        <Sparkles size={16} />
        <Input
          value={quickTarget}
          onChange={(e) => setQuickTarget(e.target.value)}
          placeholder="Quick investigation: enter a domain (example.com), IP, @username, email, +phone, AS13335, hash, or image URL..."
          aria-label="Quick investigation target"
        />
        <Button type="submit" disabled={quickLaunch.isPending || quickTarget.trim().length < 2}>
          <Radar size={15} /> {quickLaunch.isPending ? 'Creating...' : canRunInvestigation ? 'Investigate' : 'Create workspace'}
        </Button>
      </form>
      {quickError && <div className="error-message">{quickError}</div>}
    </Card>

    {showOnboarding && (
      <section className="onboarding-banner" aria-label="First-use investigation guide">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
          <div>
            <div className="eyebrow" style={{ marginBottom: 4 }}>NEW TO OSINT? START IN 3 STEPS</div>
            <b style={{ fontSize: 13 }}>From a single public clue to a verified intelligence dossier</b>
          </div>
          <button type="button" className="icon-btn" aria-label="Dismiss guide" onClick={dismissOnboarding}><X size={15} /></button>
        </div>
        <div className="onboarding-steps">
          <div className="onboarding-step">
            <b>1. Enter a public indicator</b>
            <small>{canRunInvestigation ? 'Paste a domain, IP, username, phone number, organization, or image above. ARGUS detects the type.' : 'Create a local workspace. For a public domain, the workspace offers an explicit DNS lookup when the internet is available.'}</small>
          </div>
          <div className="onboarding-step">
            <b>2. Inspect evidence &amp; provenance</b>
            <small>Every finding links back to its original collector, URL, timestamp, and confidence score—separating direct observations from inferred hypotheses.</small>
          </div>
          <div className="onboarding-step">
            <b>3. Explore connections &amp; export</b>
            <small>Open Graph 2.0 to trace relationships, review matches or conflicts, and export a 15-section PDF, Markdown, HTML, CSV, or JSON report.</small>
          </div>
        </div>
      </section>
    )}

    <div className="stats-grid">
      <StatCard label="Active investigations" value={isLoading ? '—' : activeCount} hint={`${stats?.completed_investigations ?? 0} completed`} icon={<Radar size={17} />} />
      <StatCard label="Evidence records" value={isLoading ? '—' : stats?.evidence ?? 0} hint="Source-attributed observations" icon={<Globe2 size={17} />} />
      <StatCard label="Discovered entities" value={isLoading ? '—' : stats?.entities ?? 0} hint={`${stats?.relationships_count ?? 0} total graph links`} icon={<Fingerprint size={17} />} />
      <StatCard label="High-conf links" value={isLoading ? '—' : stats?.high_confidence_relationships ?? 0} hint="Confidence >= 80%" icon={<ShieldCheck size={17} />} />
      <StatCard label="Unresolved conflicts" value={isLoading ? '—' : stats?.unresolved_contradictions ?? 0} hint="Contradictory observations" icon={<AlertTriangle size={17} />} />
      <StatCard label="Awaiting review" value={isLoading ? '—' : stats?.pending_resolutions ?? 0} hint={`${stats?.active_hypotheses ?? 0} active hypotheses`} icon={<Lightbulb size={17} />} />
    </div>

    <div className="content-grid dashboard-grid">
      <div className="page-stack" style={{ gap: 14 }}>
        <Card className="activity-card">
          <div className="card-heading">
            <div><h2>Recent &amp; active investigations</h2><p>Latest intelligence workspaces from your local database</p></div>
            <Link to="/investigations" className="text-link">View all <ArrowUpRight size={14} /></Link>
          </div>
          {(investigations?.items?.length ?? 0) > 0 ? (
            <div className="table-wrap">
              <table>
                <thead><tr><th>INVESTIGATION</th><th>TARGET</th><th>MODE</th><th>STATUS</th><th>ENTITIES</th><th>UPDATED</th><th /></tr></thead>
                <tbody>{investigations!.items.slice(0, 6).map((item) => (
                  <tr key={item.id}>
                    <td><Link className="table-title" to={`/investigations/${item.id}`}>{item.title}</Link><small>#{item.id} · {item.target_type}</small></td>
                    <td><span className="mono">{item.target}</span></td>
                    <td><Badge>{item.mode || 'standard'}</Badge></td>
                    <td><Badge className={statusClass[item.status] || ''}><i className="badge-dot" />{usesEmbeddedAndroidBackend() && item.status === 'pending' ? 'Created' : item.status.replace(/_/g, ' ')}</Badge></td>
                    <td className="numeric">{item.entities_count}</td>
                    <td className="muted">{item.updated_at ? new Date(item.updated_at).toLocaleDateString() : '—'}</td>
                    <td><Link to={`/investigations/${item.id}`} className="row-arrow" aria-label={`Open ${item.title}`}><ArrowRight size={15} /></Link></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : (
            <EmptyState icon={<Radar size={22} />} title="No investigations yet" description="Use the quick launcher above or create your first investigation to start collecting public intelligence." action={<Link to="/investigations?new=1"><Button size="sm"><Plus size={14} /> Create investigation</Button></Link>} />
          )}
        </Card>

        <Card className="activity-card">
          <div className="card-heading">
            <div><h2>Important findings &amp; matches awaiting review</h2><p>High-confidence discovered indicators and proposed entity resolutions</p></div>
            <Link to="/entities" className="text-link">Entity explorer <ArrowUpRight size={14} /></Link>
          </div>
          {(recentFindings.length > 0 || pendingResolutions.length > 0) ? (
            <div className="run-list">
              {pendingResolutions.map((res) => (
                <div className="run-item" key={`res-${res.id}`}>
                  <div className="run-main">
                    <b>Match review · {res.source_value} ↔ {res.target_value}</b>
                    <small>{res.classification.replace(/_/g, ' ')} ({Math.round(res.confidence * 100)}%) in {res.investigation_title}</small>
                  </div>
                  <Link to={`/investigations/${res.investigation_id}?tab=intelligence`} className="pivot-btn">Review <ArrowRight size={11} /></Link>
                </div>
              ))}
              {recentFindings.slice(0, 6).map((ent) => (
                <div className="run-item" key={`ent-${ent.id}`}>
                  <div className="run-main">
                    <b>[{ent.type}] {ent.label}</b>
                    <small>{ent.value} · {Math.round(ent.confidence * 100)}% conf · {ent.source_count} source(s) · {ent.investigation_title}</small>
                  </div>
                  <Link to={`/investigations/${ent.investigation_id}`} className="text-link">Inspect <ArrowUpRight size={13} /></Link>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-inline">No discovered findings or pending resolution matches yet. Run an investigation to populate findings.</div>
          )}
        </Card>
      </div>

      <div className="right-stack">
        <Card className="health-card">
          <div className="card-heading">
            <div><h2>Source availability &amp; collectors</h2><p>{canRunInvestigation ? 'Registered adapters and recent execution health' : 'The Android local engine exposes only reviewed manual lookups.'}</p></div>
            <Badge className={isError ? 'status-failed' : failedRuns.length > 0 ? 'status-warning' : 'status-completed'}>
              {!canRunInvestigation ? 'Limited modules' : isError ? 'Unavailable' : failedRuns.length > 0 ? `${failedRuns.length} degraded` : `${sourceSummary.registered_collectors ?? 38} registered`}
            </Badge>
          </div>
          <div className="health-list">
            <div><span className="health-icon"><Boxes size={15} /></span><span><b>Collector catalog</b><small>{canRunInvestigation ? `${sourceSummary.registered_collectors ?? 38} built-in modules · ${stats?.module_runs?.completed ?? 0} completed · ${stats?.module_runs?.failed ?? 0} failed` : 'Automated collection is not available in Android local mode.'}</small></span><i className={`status-dot ${isError ? 'status-failed' : ''}`} /></div>
            <div><span className="health-icon"><Activity size={15} /></span><span><b>Task queue</b><small>{stats?.task_queue?.queued ?? 0} queued · {stats?.task_queue?.running ?? 0} running · {stats?.task_queue?.failed ?? 0} failed</small></span><i className={`status-dot ${(stats?.task_queue?.running || 0) > 0 ? '' : 'status-neutral'}`} /></div>
{canRunInvestigation && <div><span className="health-icon"><ShieldCheck size={15} /></span><span><b>Optional providers</b><small>AI: {sourceSummary.ai_configured ? 'configured' : 'not set'} · HIBP: {sourceSummary.hibp_configured ? 'key set' : 'public mode'} · Google OAuth: {sourceSummary.google_oauth_ready ? 'ready' : 'not set'}</small></span><i className={`status-dot ${sourceSummary.ai_configured ? '' : 'status-neutral'}`} /></div>}
          </div>
          {failedRuns.length > 0 && (
            <div className="run-list" style={{ marginTop: 12 }}>
              {failedRuns.slice(0, 3).map((fr) => (
                <div className="run-item" key={fr.id}>
                  <div className="run-main">
                    <b><CircleAlert size={11} style={{ display: 'inline', verticalAlign: '-1px', color: 'var(--argus-red)' }} /> {fr.module_id}</b>
                    <small className="run-error">{fr.error_message || 'Collector execution failed'}</small>
                  </div>
                  <Link to={`/investigations/${fr.investigation_id}?tab=evidence`} className="text-link">Logs <ArrowUpRight size={12} /></Link>
                </div>
              ))}
            </div>
          )}
          <div className="health-note">Metrics reflect recorded database runs and server configuration—no synthetic health probes. Sequential in-process runner. <Link to="/modules" className="text-link">Manage sources</Link></div>
        </Card>

        <Card className="health-card">
          <div className="card-heading">
            <div><h2>Agent activity</h2><p>AI Mode prompts &amp; analyst tasks</p></div>
            <Link to="/ai" className="text-link">AI Analyst <ArrowUpRight size={14} /></Link>
          </div>
          <div className="health-list">
            <div><span className="health-icon"><Bot size={15} /></span><span><b>Prompt tasks</b><small>{stats?.agent_activity?.pending_prompts ?? 0} pending · {stats?.agent_activity?.executed_prompts ?? 0} executed · {stats?.agent_activity?.approved_prompts ?? 0} approved</small></span></div>
          </div>
          {agentPrompts.length > 0 ? (
            <div className="run-list" style={{ marginTop: 10 }}>
              {agentPrompts.slice(0, 4).map((p) => (
                <div className="run-item" key={p.id}>
                  <div className="run-main">
                    <b>{p.title}</b>
                    <small>{p.investigation_title} · {p.execution_mode}{p.executed_by ? ` · by ${p.executed_by}` : ''}</small>
                  </div>
                  <Badge>{p.status}</Badge>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-inline">No AI task prompts queued yet. Open any investigation's AI Mode tab to dispatch agent prompts.</div>
          )}
        </Card>

        <Card className="quick-card">
          <div className="card-heading">
            <div><h2>Recent graph changes</h2><p>{stats?.change_events ?? 0} temporal diffs · {stats?.relationships_count ?? 0} links</p></div>
            <Link to="/graph" className="text-link">Graph <ArrowUpRight size={14} /></Link>
          </div>
          {recentChanges.length > 0 ? (
            <div className="run-list">
              {recentChanges.slice(0, 4).map((ch) => (
                <div className="run-item" key={ch.id}>
                  <div className="run-main">
                    <b><GitCompare size={11} style={{ display: 'inline', verticalAlign: '-1px' }} /> {ch.change_type.replace(/_/g, ' ')}</b>
                    <small>{ch.summary} ({ch.investigation_title})</small>
                  </div>
                  <Link to={`/investigations/${ch.investigation_id}/graph`} className="text-link">Graph</Link>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-inline">No snapshot changes recorded yet. Temporal diffs appear after collection runs.</div>
          )}
        </Card>
      </div>
    </div>
  </div>
}
