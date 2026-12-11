import { FormEvent, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowRight, ArrowUpRight, BriefcaseBusiness, CircleAlert, Crosshair, FileSearch, GitFork, Plus } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Investigation, type TargetType } from '../lib/api'
import { useConnectivity } from '../lib/connectivity'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'

type CaseSummary = Pick<Investigation, 'id' | 'title' | 'target' | 'target_type' | 'status' | 'updated_at'>
type Dashboard = {
  recent_activity: CaseSummary[]
  running_investigations?: number
  recent_findings: { id: number; investigation_id: number; label: string; value: string; type: string; investigation_title: string }[]
  recent_failed_runs: { id: number; investigation_id: number; module_id: string; error_message?: string }[]
  pending_resolution_items: { id: number; investigation_id: number; source_value: string; target_value: string }[]
  unresolved_contradictions: number
}

const statusClass: Record<string, string> = {
  running: 'status-running', queued: 'status-pending', paused: 'status-warning', recovering: 'status-warning',
  completed: 'status-completed', partially_completed: 'status-warning', failed: 'status-failed',
}

export function DashboardPage() {
  const navigate = useNavigate()
  const backend = useConnectivity((state) => state.backendStatus)
  const [target, setTarget] = useState('')
  const [detecting, setDetecting] = useState(false)
  const [error, setError] = useState('')
  const dashboard = useQuery({
    queryKey: ['dashboard'],
    queryFn: ({ signal }) => api<Dashboard>('/api/v1/dashboard', { signal }),
    refetchInterval: 10000,
  })
  const stats = dashboard.data
  const investigations = stats?.recent_activity || []
  const findings = stats?.recent_findings || []
  const failures = stats?.recent_failed_runs || []
  const matches = stats?.pending_resolution_items || []
  const conflicts = stats?.unresolved_contradictions || 0

  async function reviewTarget(event: FormEvent) {
    event.preventDefault()
    const value = target.trim()
    if (!value || detecting) return
    setDetecting(true)
    setError('')
    try {
      const detected = await api<{ target_type: TargetType; normalized: string; ambiguous?: boolean }>(
        `/api/v1/targets/detect?q=${encodeURIComponent(value)}`,
      )
      navigate('/investigations?new=1', { state: {
        prefillTarget: detected.normalized, prefillType: detected.target_type,
        reviewType: Boolean(detected.ambiguous),
      } })
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not detect the target type.')
    } finally {
      setDetecting(false)
    }
  }

  return <div className="page-stack home">
    <section className="home-hero" aria-labelledby="home-title">
      <div className="home-hero-content">
        <p className="home-kicker"><span /> ARGUS</p>
        <h1 id="home-title">Every clue has<br className="home-title-break" /> a connection.</h1>
        <p className="home-intro">Start with a domain, public URL, or other clue. Follow what the sources can establish.</p>
        <form className="home-launch" onSubmit={(event) => void reviewTarget(event)}>
          <Crosshair size={19} aria-hidden="true" />
          <input value={target} onChange={(event) => setTarget(event.target.value)} aria-label="Investigation target" placeholder="Enter a clue, e.g. example.org" autoComplete="off" />
          <Button type="submit" disabled={detecting || target.trim().length < 2}>{detecting ? 'Checking…' : 'Review target'}<ArrowRight size={16} /></Button>
        </form>
        {error && <p className="error-message" role="alert">{error}</p>}
        <Link className="home-action" to="/investigations?new=1"><Plus size={16}/> New investigation</Link>
      </div>
    </section>

    <div className="home-status">
      <span className={backend === 'ready' ? 'home-connected' : ''}><Activity size={16} />{backend === 'ready' ? 'Engine connected' : backend === 'starting' ? 'Starting engine' : 'Check engine connection'}</span>
      {typeof stats?.running_investigations === 'number' && <span><i className="home-separator" />{stats.running_investigations} running</span>}
      <Link to="/settings">Connection settings <ArrowUpRight size={14} /></Link>
    </div>

    {dashboard.isError && <p className="error-message" role="alert">Could not refresh the workspace. <button className="text-link" type="button" onClick={() => void dashboard.refetch()}>Retry</button></p>}
    <div className="home-grid">
      <section className="home-panel" aria-labelledby="recent-cases">
        <div className="home-panel-heading"><h2 id="recent-cases"><BriefcaseBusiness size={19}/> Recent investigations</h2><Link to="/investigations">View all <ArrowUpRight size={14}/></Link></div>
        {dashboard.isPending && <p className="home-empty" role="status">Loading investigations…</p>}
        {!!stats && !investigations.length && <p className="home-empty">Your investigations will appear here after you create a case.</p>}
        <ul className="home-list">{investigations.map(item => (
          <li key={item.id}>
            <Link to={`/investigations/${item.id}`}>
              <span className="home-list-label"><strong>{item.title}</strong><small>{item.target}</small></span>
              <Badge className={statusClass[item.status] || 'status-muted'}>{item.status === 'pending' ? 'Pending' : item.status.replace(/_/g, ' ')}</Badge>
              <ArrowRight size={15} aria-hidden="true"/>
            </Link>
          </li>
        ))}</ul>
      </section>

      <section className="home-panel" aria-labelledby="workspace-notices">
        <div className="home-panel-heading"><h2 id="workspace-notices"><CircleAlert size={19}/> Needs attention</h2></div>
        {!!stats && !(failures.length || matches.length || conflicts) && <p className="home-empty">No collection errors, possible matches or conflicts awaiting review.</p>}
        <ul className="home-list">
          {failures.slice(0, 3).map(item => <li key={`failure-${item.id}`}>
            <Link to={`/investigations/${item.investigation_id}?tab=evidence`}><span className="home-list-label"><strong>Source error</strong><small>{item.module_id} · {item.error_message || 'Collection failed'}</small></span><ArrowRight size={15}/></Link>
          </li>)}
          {matches.slice(0, 3).map(item => <li key={`match-${item.id}`}>
            <Link to={`/investigations/${item.investigation_id}?tab=intelligence`}><span className="home-list-label"><strong>Possible match</strong><small>{item.source_value} ↔ {item.target_value}</small></span><ArrowRight size={15}/></Link>
          </li>)}
          {conflicts > 0 && <li><Link to="/investigations"><span className="home-list-label"><strong>{conflicts} unresolved {conflicts === 1 ? 'conflict' : 'conflicts'}</strong></span><ArrowRight size={15}/></Link></li>}
        </ul>
      </section>

      <section className="home-panel home-discoveries" aria-labelledby="recent-discoveries">
        <div className="home-panel-heading"><h2 id="recent-discoveries"><FileSearch size={19}/> Recent discoveries</h2><Link to="/graph"><GitFork size={14}/> Open graph</Link></div>
        {!!stats && !findings.length && <p className="home-empty">Findings appear as you collect evidence in your investigations.</p>}
        <ul className="home-list">{findings.slice(0, 5).map(item => (
          <li key={item.id}><Link to={`/investigations/${item.investigation_id}?tab=evidence`}>
            <span className="home-list-label"><strong>{item.label}</strong><small>{item.investigation_title}</small></span><Badge>{item.type}</Badge><ArrowRight size={15}/>
          </Link></li>
        ))}</ul>
      </section>
    </div>
  </div>
}
