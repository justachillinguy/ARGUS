import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, CircleAlert, KeyRound, Puzzle, RadioTower } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../store/auth'
type Coverage = {id: string; name: string; targets: string[]; status: 'live' | 'limited' | 'offline' | 'unavailable'; details: string}
const coverageLabels = { live: 'Public lookup', limited: 'Limited scope', offline: 'On-device', unavailable: 'Unavailable' }

import { usesEmbeddedAndroidBackend } from '../lib/platform'
import { api } from '../lib/api'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'

const TYPE_FILTERS = ['all', 'domain', 'ip', 'url', 'email', 'username', 'name', 'organization', 'phone', 'crypto', 'hash', 'cert', 'asn', 'image']

export function ModulesPage() {
  const embedded = usesEmbeddedAndroidBackend()
  const account = useAuth((state) => state.user?.id)
  const coverage = useQuery({ queryKey: ['embedded-collector-coverage', account],
    queryFn: ({ signal }) => api<{ collectors: Coverage[] }>('/api/v1/runtime/collector-coverage', { signal }),
    enabled: embedded && account !== undefined, networkMode: 'always', retry: false,
  })
  const { data, isLoading } = useQuery({ queryKey: ['modules'], queryFn: () => api<any>('/api/v1/modules'), enabled: !embedded })
  const [typeFilter, setTypeFilter] = useState('all')
  const [manifestText, setManifestText] = useState('')
  const [entrypoint, setEntrypoint] = useState('')
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  const registerPlugin = useMutation({
    mutationFn: () => api('/api/v1/plugins', { method: 'POST', body: JSON.stringify({ manifest: JSON.parse(manifestText), entrypoint }) }),
    onSuccess: () => { setManifestText(''); setEntrypoint(''); queryClient.invalidateQueries({ queryKey: ['modules'] }) },
  })

  const modules = (data?.modules || []).filter((m: any) => typeFilter === 'all' || (m.supported_types || []).includes(typeFilter))
  const plugins = data?.plugins || []

  const submitPlugin = (e: FormEvent) => {
    e.preventDefault()
    registerPlugin.mutate()
  }

  if (embedded) {
    const rows = coverage.data?.collectors || []
    const filtered = rows.filter((entry) => typeFilter === 'all' || entry.targets.includes(typeFilter))
    return <div className="page-stack">
      <div className="page-heading"><div><div className="eyebrow">ON-DEVICE CAPABILITIES</div><h1>Data sources</h1>
        <p>Server collectors are listed separately from what runs on this Android device. Live steps use internet; offline steps do not.</p></div>
        {!!rows.length && <Badge className="status-muted">{rows.length} catalog entries</Badge>}</div>
      <div className="entity-filter-pills">{[...TYPE_FILTERS, 'gaia'].map((f) =>
        <button key={f} className={typeFilter === f ? 'active' : ''} onClick={() => setTypeFilter(f)}>{f}</button>
      )}</div>
      {coverage.isPending && <Card>Reading embedded collector coverage…</Card>}
      {coverage.isError && <Card>Collector coverage could not be loaded from the local engine.</Card>}
      <div className="module-grid">{filtered.map((entry) => <Card className="module-card" key={entry.id}>
        <div className="module-card-top"><RadioTower size={18}/><Badge>{coverageLabels[entry.status]}</Badge></div>
        <h3>{entry.name}</h3><p>{entry.details}</p><small>Inputs: {entry.targets.join(', ')}</small>
        {entry.status !== 'unavailable' && <Link className="mini-link" to={`/investigations?new=1&targetType=${encodeURIComponent(entry.targets[0])}`}>Open a case <ArrowRight size={13}/></Link>}
      </Card>)}</div>
    </div>
  }

  return <div className="page-stack">
    <div className="page-heading"><div><div className="eyebrow">COLLECTION ECOSYSTEM</div><h1>Data sources, modules & plugins</h1><p>Inspect implemented collectors and their observed run history. Provider health is only shown when an explicit health check has actually run.</p></div><Badge className="status-muted">{data?.modules?.length || 0} registered modules</Badge></div>
    <div className="entity-filter-pills">
      {TYPE_FILTERS.map((f) => (
        <button key={f} className={typeFilter === f ? 'active' : ''} onClick={() => setTypeFilter(f)}>{f}</button>
      ))}
    </div>
    <div className="section-title"><div><h2>Built-in collection modules</h2><p>Review supported inputs, setup requirements, and recorded runs.</p></div><span>{modules.length} MODULES</span></div>
    <div className="module-grid">
      {isLoading ? <Card>Loading modules...</Card> : modules.map((module: any) => {
        const lastRun = module.recent_run_summary || {}
        const configLabel = module.required_credentials?.length
          ? module.configured ? 'Required credentials configured' : 'Missing required credentials'
          : module.optional_credentials?.length
            ? module.optional_credentials_configured ? 'Public mode · optional credentials configured' : 'Public mode · optional credentials not set'
            : 'No credentials required'
        return <Card className="module-card" key={module.id}>
          <div className="module-card-top"><div className="module-icon"><RadioTower size={18}/></div><Badge className="status-muted">{module.execution_disabled_reason ? 'Unavailable' : 'Health not checked'}</Badge></div>
          <h3>{module.name}</h3>
          <p>{module.description}</p>
          <div className="module-meta"><span>MODULE ID</span><code>{module.id}</code></div>
          <div className="module-telemetry">
            <small>{configLabel}</small>
            {module.execution_disabled_reason && <small>{module.execution_disabled_reason}</small>}
            <small>Rate cap {module.rate_limit_rpm || 30} rpm</small>
            <small>Last run: {lastRun.last_status || 'Not run'}</small>
          </div>
          <div className="module-footer">
            <span>Supports {module.supported_types.join(', ')}</span>
            {!module.execution_disabled_reason && <button className="pivot-btn" onClick={() => navigate(`/investigations?new=1&targetType=${encodeURIComponent(module.supported_types[0] || 'domain')}&title=${encodeURIComponent(module.name)}`)}>Open a case <ArrowRight size={11}/></button>}
          </div>
        </Card>
      })}
    </div>

    <div className="section-title provider-title"><div><h2>Provider integrations</h2><p>Optional external APIs. Credentials belong in the backend environment, never in the browser.</p></div></div>
    <div className="provider-grid">{data?.provider_integrations?.map((provider: any) => {
      const status = String(provider.status || '')
      const unavailable = /unavailable|not_implemented/i.test(status)
      const unused = /not_used/i.test(status)
      const publicFeed = /public_feed/i.test(status)
      const needsSetup = /not_configured|optional|not_connected|scope_required|requires_/i.test(status)
      const badge = unavailable ? 'Unavailable' : unused ? 'Present but not used' : publicFeed ? 'Public feed · not checked' : needsSetup ? (provider.configured ? 'Setup / scope needed' : 'Optional · not configured') : provider.configured ? 'Configured · not checked' : 'Not configured'
      const tone = unavailable || needsSetup ? 'status-warning' : unused ? 'status-muted' : provider.runtime_health === 'healthy' ? 'status-completed' : 'status-warning'
      return <Card className="provider-card" key={provider.id}><div className="provider-icon"><KeyRound size={17}/></div><div className="provider-main"><b>{provider.name}</b><p>{provider.scope}</p><small>Configuration: {status.replace(/_/g, ' ')} · Runtime health: {provider.runtime_health || 'not checked'}</small></div><Badge className={tone}>{badge}</Badge></Card>
    })}</div>

    <div className="section-title provider-title"><div><h2>Isolated Plugin SDK ({plugins.length})</h2><p>Administrators can run locally installed, trusted plugin code in a subprocess. The subprocess shares the host’s operating-system permissions.</p></div></div>
    <Card className="evidence-card">
      {plugins.length > 0 && <div className="run-list">{plugins.map((p: any) => (
        <div key={p.id} className="run-item">
          <div className="run-main"><Puzzle size={14}/> <b>{p.name}</b> <code>{p.id} v{p.version}</code><small>Permissions: {(p.permissions || []).join(', ') || 'none'}</small></div>
          <Badge className={p.enabled ? 'status-completed' : 'status-muted'}>{p.enabled ? 'Enabled by administrator' : 'Disabled'}</Badge>
        </div>
      ))}</div>}
      <form className="modal-form" onSubmit={submitPlugin}>
        <label>Register plugin manifest JSON (Admin)
          <textarea className="input textarea" rows={4} value={manifestText} onChange={(e) => setManifestText(e.target.value)} placeholder='{"schema_version":"1.0","id":"custom.passive-dns","name":"Custom Passive DNS","version":"1.0.0","supported_entities":["domain"],"permissions":["evidence:write"],"execution":{"mode":"isolated-worker","timeout_seconds":15}}'/>
        </label>
        <div className="form-two">
          <label>Worker script path inside backend/plugins/ (optional)<input className="input" value={entrypoint} onChange={(e) => setEntrypoint(e.target.value)} placeholder="my_plugin.py"/></label>
          <div style={{display:'flex', alignItems:'flex-end'}}><Button type="submit" disabled={!manifestText.trim() || registerPlugin.isPending}>{registerPlugin.isPending ? 'Validating...' : 'Register plugin'}</Button></div>
        </div>
        {registerPlugin.error && <div className="error-message">{registerPlugin.error.message}</div>}
      </form>
    </Card>

    <Card className="notice-card"><CircleAlert size={18}/><div><b>Authorized public-source intelligence</b><p>ARGUS prioritizes free, public, verifiable OSINT feeds and never fabricates data when an optional API key is absent.</p></div></Card>
  </div>
}
