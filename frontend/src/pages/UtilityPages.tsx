import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, Bookmark, Database, Download, FileText, Globe2, KeyRound, Search, ShieldCheck, Sparkles, Users, Workflow } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, downloadReport, Entity, Investigation } from '../lib/api'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { EmptyState } from '../components/EmptyState'
import { PasswordChangeForm } from '../components/PasswordChangeForm'

export function SearchPage() {
  const [params, setParams] = useSearchParams()
  const [mode, setMode] = useState<'keyword' | 'nl'>('keyword')
  const [query, setQuery] = useState(params.get('q') || '')
  const [active, setActive] = useState(params.get('q') || '')
  const [entityType, setEntityType] = useState('')
  const [minConf, setMinConf] = useState(0)
  const queryClient = useQueryClient()

  const { data, isFetching, error } = useQuery({
    queryKey: ['global-search', active, entityType, minConf],
    queryFn: () => api<any>(`/api/v1/search?q=${encodeURIComponent(active)}&entity_type=${encodeURIComponent(entityType)}&min_confidence=${minConf}`),
    enabled: mode === 'keyword' && (active.length >= 2 || !!entityType),
  })

  const nlSearch = useMutation({
    mutationFn: (q: string) => api<any>('/api/v1/search/nl', { method: 'POST', body: JSON.stringify({ query: q }) }),
  })

  const { data: savedSearches } = useQuery({ queryKey: ['saved-searches'], queryFn: () => api<{items: any[]}>('/api/v1/saved-searches') })
  const saveSearch = useMutation({
    mutationFn: () => api('/api/v1/saved-searches', { method: 'POST', body: JSON.stringify({ name: query.slice(0, 48), query_text: query, filters: { mode, entityType, minConf } }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['saved-searches'] }),
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const trimmed = query.trim()
    if (!trimmed && !entityType) return
    if (mode === 'nl') {
      nlSearch.mutate(trimmed)
    } else {
      setActive(trimmed)
      setParams(trimmed ? { q: trimmed } : {})
    }
  }

  return <div className="page-stack">
    <div className="page-heading">
      <div><div className="eyebrow">GLOBAL INTELLIGENCE INDEX</div><h1>Search & natural-language discovery</h1><p>Search across entities, evidence, relationships, contradictions, and uninvestigated indicators.</p></div>
      <div className="layout-pills">
        <button className={mode === 'keyword' ? 'active' : ''} onClick={() => setMode('keyword')}>Filtered search</button>
        <button className={mode === 'nl' ? 'active' : ''} onClick={() => setMode('nl')}><Sparkles size={12}/> NL Query</button>
      </div>
    </div>

    <Card className="search-page-card">
      <form className="search-large" onSubmit={submit}>
        <Search size={19}/>
        <Input placeholder={mode === 'nl' ? 'Ask e.g. "Show entities that appear in more than one investigation"' : 'Search domains, IPs, handles, evidence sources...'} value={query} onChange={(e) => setQuery(e.target.value)}/>
        <Button type="submit" disabled={query.trim().length < 2 && !entityType}><Search size={15}/> Search</Button>
        {query.trim().length >= 2 && <Button type="button" variant="secondary" onClick={() => saveSearch.mutate()}><Bookmark size={14}/> Save</Button>}
      </form>
      {mode === 'keyword' && (
        <div className="search-filters-row">
          <select className="input" value={entityType} onChange={(e) => setEntityType(e.target.value)}>
            <option value="">All entity types</option>
            {['domain', 'subdomain', 'ip', 'url', 'asn', 'cert', 'email', 'username', 'social_profile', 'person', 'organization', 'phone', 'crypto', 'hash', 'image', 'breach', 'vulnerability', 'threat_indicator'].map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </select>
          <label className="conf-slider"><span>Min confidence: {Math.round(minConf * 100)}%</span><input type="range" min={0} max={0.95} step={0.05} value={minConf} onChange={(e) => setMinConf(Number(e.target.value))}/></label>
        </div>
      )}
      {mode === 'nl' && (
        <div className="suggestion-row">
          {[
            'Show entities that appear in more than one investigation',
            'Find evidence that conflicts with current hypotheses',
            'Show all entities discovered through certificate transparency',
            'Which newly discovered indicators have not been investigated yet?',
            'Find domains connected through verified relationships',
          ].map((ex) => (
            <button key={ex} type="button" onClick={() => { setQuery(ex); nlSearch.mutate(ex) }}>{ex}</button>
          ))}
        </div>
      )}
      {(savedSearches?.items?.length || 0) > 0 && (
        <div className="pivot-chips" style={{marginTop: '10px'}}>
          {savedSearches!.items.map((s: any) => (
            <button key={s.id} className="pivot-btn" onClick={() => { setQuery(s.query_text); if (s.filters?.mode === 'nl') { setMode('nl'); nlSearch.mutate(s.query_text) } else { setMode('keyword'); setActive(s.query_text) } }}>
              <Bookmark size={11}/> {s.name}
            </button>
          ))}
        </div>
      )}
    </Card>

    {mode === 'nl' && nlSearch.data && (
      <Card>
        <div className="card-heading"><div><h2>{nlSearch.data.explanation}</h2><p>Intent: <code>{nlSearch.data.intent}</code></p></div><Badge>{nlSearch.data.results.length} results</Badge></div>
        {nlSearch.data.results.length ? (
          <div className="run-list">
            {nlSearch.data.results.map((r: any, idx: number) => (
              <div key={idx} className="search-result">
                <div className="result-icon"><Sparkles size={15}/></div>
                <div><b>{r.title || r.value || `${r.source} → ${r.target}` || r.source_name}</b><span className="mono">{r.explanation || r.entity_type || r.target_type || r.type || r.module_id}</span></div>
                <Badge>{r.kind}</Badge>
                {r.investigation_id && <Link to={`/investigations/${r.investigation_id}`} className="text-link">Open <ArrowUpRight size={13}/></Link>}
              </div>
            ))}
          </div>
        ) : <div className="empty-inline">No matching records for that query.</div>}
      </Card>
    )}

    {mode === 'keyword' && (active || entityType) && (
      <div className="search-results">
        <div className="section-title"><div><h2>Results {active ? `for “${active}”` : ''}</h2><p>{isFetching ? 'Searching...' : `${data?.entities?.length || 0} entities · ${data?.evidence?.length || 0} evidence records`}</p></div></div>
        {error && <div className="error-message">{(error as Error).message}</div>}
        <Card>
          <h3 className="result-section-title">Entities</h3>
          {data?.entities?.length ? data.entities.map((item: any) => <div className="search-result" key={`e-${item.id}`}><div className="result-icon"><Globe2 size={16}/></div><div><b>{item.label}</b><span className="mono">{item.value}</span></div><Badge>{item.type}</Badge><Link to={`/investigations/${item.investigation_id}`} className="text-link">Open <ArrowUpRight size={13}/></Link></div>) : <div className="empty-inline">No entity matches.</div>}
          <div className="result-divider"/>
          <h3 className="result-section-title">Evidence</h3>
          {data?.evidence?.length ? data.evidence.map((item: any) => <div className="search-result" key={`v-${item.id}`}><div className="result-icon"><FileText size={16}/></div><div><b>{item.source_name}</b><span>{item.module_id} · {item.verification_status} · {item.freshness_status}</span></div><Badge>Evidence</Badge><Link to={`/investigations/${item.investigation_id}`} className="text-link">Open <ArrowUpRight size={13}/></Link></div>) : <div className="empty-inline">No evidence matches.</div>}
        </Card>
      </div>
    )}
  </div>
}

export function EntitiesPage() {
  const [typeFilter, setTypeFilter] = useState('')
  const [minConf, setMinConf] = useState(0)
  const [offset, setOffset] = useState(0)
  const limit = 100
  const { data, isLoading } = useQuery({
    queryKey: ['entities-global', typeFilter, minConf, offset],
    queryFn: () => api<{items: (Entity & {investigation_id: number})[]; total: number}>(`/api/v1/entities?entity_type=${encodeURIComponent(typeFilter)}&min_confidence=${minConf}&limit=${limit}&offset=${offset}`),
  })
  return <div className="page-stack">
    <div className="page-heading"><div><div className="eyebrow">NORMALIZED INTELLIGENCE</div><h1>Entity explorer</h1><p>Filter entities across all owned investigations by type, confidence, and source count.</p></div><Badge>{data?.total || 0} entities</Badge></div>
    <Card className="graph-filter-bar">
      <select className="input" value={typeFilter} onChange={(e) => { setTypeFilter(e.target.value); setOffset(0) }}>
        <option value="">All types</option>
        {['domain', 'subdomain', 'ip', 'url', 'asn', 'cert', 'email', 'username', 'social_profile', 'person', 'organization', 'phone', 'crypto', 'hash', 'image', 'breach', 'vulnerability', 'threat_indicator'].map((t) => (
          <option key={t} value={t}>{t}</option>
        ))}
      </select>
      <label className="conf-slider"><span>Min confidence: {Math.round(minConf * 100)}%</span><input type="range" min={0} max={0.95} step={0.05} value={minConf} onChange={(e) => { setMinConf(Number(e.target.value)); setOffset(0) }}/></label>
      {(data?.total || 0) > limit && (
        <div className="graph-page-controls">
          <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => setOffset((v) => Math.max(0, v - limit))}>Previous</Button>
          <span>{offset + 1}–{Math.min(offset + limit, data?.total || 0)} of {data?.total || 0}</span>
          <Button size="sm" variant="secondary" disabled={offset + limit >= (data?.total || 0)} onClick={() => setOffset((v) => v + limit)}>Next</Button>
        </div>
      )}
    </Card>
    <Card>{isLoading ? <div className="loading-state">Loading entities...</div> : data?.items.length ? <div className="entity-table">{data.items.map((item) => <div className="entity-row" key={item.id}><div className="entity-type-icon"><Globe2 size={15}/></div><div className="entity-data"><b>{item.label}</b><span className="mono">{item.value}</span><small className="muted">Sources: {item.source_count || 1}</small></div><Badge>{item.type}</Badge><div className="confidence"><div><span style={{width: `${Math.round(item.confidence * 100)}%`}}/></div><small>{Math.round(item.confidence * 100)}%</small></div><Link to={`/investigations/${item.investigation_id}`} className="text-link">Investigation <ArrowUpRight size={13}/></Link></div>)}</div> : <EmptyState icon={<Globe2 size={22}/>} title="No entities yet" description="Start an investigation to populate the entity explorer."/>}</Card>
  </div>
}

export function ReportsPage() {
  const [redact, setRedact] = useState(false)
  const [downloadErr, setDownloadErr] = useState('')
  const { data } = useQuery({ queryKey: ['investigations'], queryFn: () => api<{items: Investigation[]}>('/api/v1/investigations') })
  return <div className="page-stack">
    <div className="page-heading">
      <div><div className="eyebrow">15-SECTION INTELLIGENCE REPORTS</div><h1>Reports</h1><p>Export structured reports with provenance, contradictions, hypotheses, and optional PII redaction.</p></div>
      <label className="consent-line"><input type="checkbox" checked={redact} onChange={(e) => setRedact(e.target.checked)}/><span>Redact PII (emails, phones, wallets)</span></label>
    </div>
    {downloadErr && <div className="error-message" role="alert">{downloadErr}</div>}
    <div className="report-list">{data?.items?.length ? data.items.map((item) => <Card className="report-item" key={item.id}><div className="report-icon"><FileText size={19}/></div><div className="report-info"><b>{item.title}</b><span className="mono">{item.target}</span><small>{item.entities_count} entities · {item.evidence_count} evidence records · {item.status}</small></div><div className="report-actions">{(['pdf', 'md', 'html', 'csv', 'json'] as const).map((format) => <button key={format} onClick={() => { setDownloadErr(''); downloadReport(item.id, format, redact).catch((e) => setDownloadErr(e instanceof Error ? e.message : 'Export failed')) }}><Download size={13}/>{format.toUpperCase()}</button>)}</div><Link className="text-link" to={`/investigations/${item.id}`}>Open <ArrowUpRight size={14}/></Link></Card>) : <Card><EmptyState icon={<FileText size={22}/>} title="No reportable investigations" description="Create an investigation and collect evidence to generate a report."/></Card>}</div>
  </div>
}

export function SettingsPage() {
  return <div className="page-stack">
    <div className="page-heading"><div><div className="eyebrow">CONFIGURATION</div><h1>Settings</h1><p>Manage account security and local deployment configuration.</p></div></div>
    <Card className="settings-password-card"><div><h2>Account password</h2><p>Use a unique password; ARGUS stores a scrypt hash and never returns it.</p></div><PasswordChangeForm /></Card>
    <div className="settings-grid"><Card className="settings-card"><div className="settings-icon"><Database size={18}/></div><div><h3>Storage & migrations</h3><p>SQLite is the default storage engine for Termux. Automatic schema migrations and Alembic support both SQLite and PostgreSQL.</p><Badge className="status-completed">Local persistence</Badge></div></Card><Card className="settings-card"><div className="settings-icon"><KeyRound size={18}/></div><div><h3>Provider credentials</h3><p>Set integration keys in <code>backend/.env</code>. Never paste provider secrets into the frontend or commit them to source control.</p><Badge className="status-warning">Backend environment</Badge></div></Card><Card className="settings-card"><div className="settings-icon"><ShieldCheck size={18}/></div><div><h3>Authentication</h3><p>Sessions use signed bearer tokens. Fresh local installs may bootstrap `argus` / `argus` and require changing the password before other APIs can be used.</p><Badge className="status-completed">Password rotation enforced</Badge></div></Card><Card className="settings-card"><div className="settings-icon"><Workflow size={18}/></div><div><h3>Collection safety</h3><p>Passive modules only. Public IP validation, pinned-IP HTTP/TLS connections, response-size limits and isolated plugin workers protect boundaries.</p><Badge className="status-completed">Enforced</Badge></div></Card></div>
    <Card className="settings-help"><h3>Environment configuration</h3><pre>{`# backend/.env\nARGUS_BOOTSTRAP_DEFAULT_ADMIN=true # installer only; must rotate password\nDATABASE_URL=sqlite:///./data/argus.db\nENVIRONMENT=production\n# Optional SearXNG Docker profile\nSEARXNG_URL=http://searxng:8080\nSEARXNG_ALLOW_PRIVATE_NETWORK=true`}</pre><p>Restart ARGUS after changing environment variables. The installer binds to loopback; do not expose the default credentials on a network.</p></Card>
  </div>
}

export function UsersPage() {
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const queryClient = useQueryClient()
  const { data, error, isLoading } = useQuery({ queryKey: ['users'], queryFn: () => api<any>('/api/v1/users') })
  const create = useMutation({ mutationFn: () => api('/api/v1/users', { method: 'POST', body: JSON.stringify({ display_name: name, email, password }) }), onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['users'] }); setCreating(false); setName(''); setEmail(''); setPassword('') } })
  const submit = (event: FormEvent) => { event.preventDefault(); create.mutate() }
  return <div className="page-stack"><div className="page-heading"><div><div className="eyebrow">ACCESS CONTROL</div><h1>User management</h1><p>Provision analyst accounts on this ARGUS instance.</p></div><Button onClick={() => setCreating(!creating)} disabled={!!error}>{creating ? 'Close form' : 'Add analyst'} </Button></div>{error ? <Card><EmptyState icon={<Users size={22}/>} title="Administrator access required" description={(error as Error).message}/></Card> : <Card className="users-card">{creating && <form className="user-create-form" onSubmit={submit}><label>Display name<Input value={name} onChange={(e) => setName(e.target.value)} required minLength={2}/></label><label>Email<Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required/></label><label>Temporary password<Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={12}/></label><Button type="submit" disabled={create.isPending}>{create.isPending ? 'Creating...' : 'Create analyst'}</Button>{create.error && <div className="error-message">{create.error.message}</div>}</form>}<div className="users-card-heading"><h2>Accounts</h2><Badge>{data?.items?.length || 0} users</Badge></div>{isLoading ? 'Loading users...' : data?.items?.map((item: any) => <div className="user-row" key={item.id}><div className="avatar">{item.display_name.slice(0, 1).toUpperCase()}</div><div><b>{item.display_name}</b><small>{item.email}</small></div><Badge>{item.role}</Badge><Badge className={item.is_active ? 'status-completed' : 'status-failed'}>{item.is_active ? 'Active' : 'Disabled'}</Badge></div>)}</Card>}</div>
}

export function AuditPage() {
  const { data, error } = useQuery({ queryKey: ['audit'], queryFn: () => api<any>('/api/v1/audit-logs') })
  return <div className="page-stack"><div className="page-heading"><div><div className="eyebrow">ACCOUNTABILITY</div><h1>Audit logs</h1><p>Recent authentication and investigation lifecycle events.</p></div></div>{error ? <Card><EmptyState icon={<ShieldCheck size={22}/>} title="Administrator access required" description={(error as Error).message}/></Card> : <Card><div className="table-wrap"><table><thead><tr><th>TIME</th><th>ACTOR</th><th>ACTION</th><th>RESOURCE</th><th>DETAILS</th></tr></thead><tbody>{data?.items?.map((item: any) => <tr key={item.id}><td className="muted">{new Date(item.created_at).toLocaleString()}</td><td>{item.user_id ?? 'system'}</td><td><b>{item.action}</b></td><td>{item.resource_type} #{item.resource_id}</td><td><code>{JSON.stringify(item.details)}</code></td></tr>)}</tbody></table></div></Card>}</div>
}
