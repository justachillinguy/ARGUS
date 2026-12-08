import { useQuery } from '@tanstack/react-query'
import { Activity, AlertTriangle, ArrowRight, ArrowUpRight, Boxes, CircleDot, Fingerprint, GitCompare, Globe2, Lightbulb, Plus, Radar, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, Investigation } from '../lib/api'
import { StatCard } from '../components/StatCard'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/EmptyState'

const statusClass: Record<string, string> = {
  running: 'status-running', pending: 'status-pending', paused: 'status-warning',
  completed: 'status-completed', partially_completed: 'status-warning', failed: 'status-failed', cancelled: 'status-muted',
}

export function DashboardPage() {
  const { data: stats, isLoading, isError } = useQuery({ queryKey: ['dashboard'], queryFn: () => api<any>('/api/v1/dashboard'), refetchInterval: 8000 })
  const { data: investigations } = useQuery({ queryKey: ['investigations'], queryFn: () => api<{items: Investigation[]}>('/api/v1/investigations') })
  return <div className="page-stack">
    <div className="page-heading">
      <div><div className="eyebrow">{new Date().toLocaleDateString(undefined, {weekday: 'long', month: 'long', day: 'numeric', year: 'numeric'}).toUpperCase()}</div><h1>Intelligence overview</h1><p>A snapshot of investigation counts and recorded evidence. Provider health and execution delivery are shown only where observed.</p></div>
      <Link to="/investigations"><Button><Plus size={16}/> New investigation</Button></Link>
    </div>
    <div className="stats-grid">
      <StatCard label="Active investigations" value={isLoading ? '—' : stats?.active_investigations ?? 0} hint="Pending, running, or paused" icon={<Radar size={17}/>}/>
      <StatCard label="Evidence records" value={isLoading ? '—' : stats?.evidence ?? 0} hint="Source-attributed observations" icon={<Globe2 size={17}/>}/>
      <StatCard label="Discovered entities" value={isLoading ? '—' : stats?.entities ?? 0} hint="Normalized unique indicators" icon={<Fingerprint size={17}/>}/>
      <StatCard label="High-conf links" value={isLoading ? '—' : stats?.high_confidence_relationships ?? 0} hint="Confidence >= 80%" icon={<ShieldCheck size={17}/>}/>
      <StatCard label="Unresolved conflicts" value={isLoading ? '—' : stats?.unresolved_contradictions ?? 0} hint="Contradictory observations" icon={<AlertTriangle size={17}/>}/>
      <StatCard label="Active hypotheses" value={isLoading ? '—' : stats?.active_hypotheses ?? 0} hint={`${stats?.pending_resolutions ?? 0} entity matches pending`} icon={<Lightbulb size={17}/>}/>
    </div>
    <div className="content-grid dashboard-grid">
      <Card className="activity-card">
        <div className="card-heading"><div><h2>Recent investigations</h2><p>Your latest intelligence workspaces</p></div><Link to="/investigations" className="text-link">View all <ArrowUpRight size={14}/></Link></div>
        {(investigations?.items?.length ?? 0) > 0 ? <div className="table-wrap"><table><thead><tr><th>INVESTIGATION</th><th>TARGET</th><th>MODE</th><th>STATUS</th><th>ENTITIES</th><th>UPDATED</th><th/></tr></thead><tbody>{investigations!.items.slice(0, 6).map((item) => <tr key={item.id}><td><Link className="table-title" to={`/investigations/${item.id}`}>{item.title}</Link><small>#{item.public_id.slice(0, 8)}</small></td><td><span className="mono">{item.target}</span></td><td><Badge>{item.mode || 'standard'}</Badge></td><td><Badge className={statusClass[item.status] || ''}><i className="badge-dot"/>{item.status.replace('_', ' ')}</Badge></td><td className="numeric">{item.entities_count}</td><td className="muted">{item.updated_at ? new Date(item.updated_at).toLocaleDateString() : '—'}</td><td><Link to={`/investigations/${item.id}`} className="row-arrow"><ArrowRight size={15}/></Link></td></tr>)}</tbody></table></div> : <EmptyState icon={<Radar size={22}/>} title="No investigations yet" description="Create your first investigation to start collecting public intelligence." action={<Link to="/investigations"><Button size="sm"><Plus size={14}/> Create investigation</Button></Link>}/>}
      </Card>
      <div className="right-stack">
        <Card className="health-card">
          <div className="card-heading"><div><h2>System status</h2><p>Observed from this API response</p></div><Badge className={isError ? 'status-failed' : isLoading ? 'status-muted' : 'status-completed'}>{isError ? 'Unavailable' : isLoading ? 'Checking' : 'API responding'}</Badge></div>
          <div className="health-list">
            <div><span className="health-icon"><Activity size={15}/></span><span><b>API + database query</b><small>{isError ? 'Dashboard request failed' : isLoading ? 'Waiting for response' : 'Dashboard data returned successfully'}</small></span><i className={`status-dot ${isError ? 'status-failed' : isLoading ? 'status-neutral' : ''}`}/></div>
            <div><span className="health-icon"><Boxes size={15}/></span><span><b>Recorded collection runs</b><small>{stats?.module_runs?.completed ?? 0} completed · {stats?.module_runs?.failed ?? 0} failed</small></span><Badge>Records</Badge></div>
            <div><span className="health-icon"><GitCompare size={15}/></span><span><b>Temporal change records</b><small>{stats?.change_events ?? 0} persisted events</small></span><Badge>Records</Badge></div>
            <div><span className="health-icon"><CircleDot size={15}/></span><span><b>Execution boundary</b><small>Sequential in-process runner · no distributed worker</small></span><Badge className="status-warning">Single process</Badge></div>
          </div>
          <div className="health-note">Provider availability, SSE delivery, backup health and migration recovery are not probed here.</div>
        </Card>
        <Card className="quick-card">
          <div className="card-heading"><div><h2>Quick access</h2><p>Intelligence tools</p></div></div>
          <Link to="/modules"><div className="quick-row"><span className="quick-icon"><Boxes size={16}/></span><span><b>Modules & Plugins</b><small>Declared capabilities; health not probed</small></span><ArrowRight size={15}/></div></Link>
          <Link to="/search"><div className="quick-row"><span className="quick-icon"><Globe2 size={16}/></span><span><b>Intelligent search</b><small>NL queries & filtered index</small></span><ArrowRight size={15}/></div></Link>
        </Card>
      </div>
    </div>
  </div>
}
