import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowUpRight, Bookmark, Camera, Database, Download, FileText, Globe2, KeyRound, Laptop, LogOut,
  Search, Server, ShieldCheck, Smartphone, Sparkles, Trash2, UserPlus, Users, Workflow,
} from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  api, deleteGuestWorkspace, downloadInvestigationBundle, downloadReport, Entity,
  fetchGuestSummary, Investigation, logoutSession,
} from '../lib/api'
import { getApiBase, getPlatformKind, getServerConfig, hasEmbeddedAndroidBackend } from '../lib/platform'
import { TermuxBackendUpdate } from '../components/TermuxSetup'
import { useAuth } from '../store/auth'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { EmptyState } from '../components/EmptyState'
import { PasswordChangeForm } from '../components/PasswordChangeForm'
import { ServerConnectionPanel } from '../components/ServerConnectionPanel'
import { RuntimeDiagnostics } from '../components/RuntimeDiagnostics'
import { GuestConversionModal } from '../components/GuestConversionModal'
import { STARTUP_MOTION_KEY, startupMotionEnabled } from '../components/ArgusBrand'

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
      <div><h1>Search</h1><p>Find records in your ARGUS workspace. Public search sends a query to the providers you approve.</p></div>
      <div className="layout-pills">
        <button className={mode === 'keyword' ? 'active' : ''} onClick={() => setMode('keyword')}>Workspace</button>
        <button className={mode === 'nl' ? 'active' : ''} onClick={() => setMode('nl')}><Sparkles size={12}/> Ask a question</button>
        <Link className="text-link" to="/search-fabric">Public search <ArrowUpRight size={14} /></Link>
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
          <label className="conf-slider"><span>Minimum support score {Math.round(minConf * 100)}/100</span><input type="range" min={0} max={0.95} step={0.05} value={minConf} onChange={(e) => setMinConf(Number(e.target.value))}/></label>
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
            <button key={s.id} className="pivot-btn" onClick={() => {
              setQuery(s.query_text)
              setEntityType(typeof s.filters?.entityType === 'string' ? s.filters.entityType : '')
              setMinConf(typeof s.filters?.minConf === 'number' ? s.filters.minConf : 0)
              if (s.filters?.mode === 'nl') {
                setMode('nl')
                nlSearch.mutate(s.query_text)
              } else {
                setMode('keyword')
                setActive(s.query_text)
              }
            }}>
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
  const user = useAuth((s) => s.user)
  const clear = useAuth((s) => s.clear)
  const navigate = useNavigate()
  const platform = getPlatformKind()
  const [serverVersion, setServerVersion] = useState(0)
  const [showConvert, setShowConvert] = useState(false)
  const [exportErr, setExportErr] = useState('')
  const [exportMsg, setExportMsg] = useState('')
  const [deletingGuest, setDeletingGuest] = useState(false)
  const [startupMotion, setStartupMotion] = useState(startupMotionEnabled)

  const serverCfg = getServerConfig()
  const isGuest = Boolean(user?.is_guest)
  const effectiveEndpoint = serverCfg.mode === 'server'
    ? serverCfg.serverUrl
    : (getApiBase() || (typeof window !== 'undefined' ? window.location.origin : 'local'))

  const { data: guestSummary } = useQuery({
    queryKey: ['guest-summary', serverVersion],
    queryFn: fetchGuestSummary,
    enabled: isGuest,
  })

  const handleLogout = async () => {
    await logoutSession()
    clear()
    navigate('/login')
  }

  const handleExportAll = async () => {
    setExportErr('')
    setExportMsg('')
    try {
      await downloadInvestigationBundle()
      setExportMsg('Exported all owned investigations as a checksummed JSON bundle.')
    } catch (e) {
      setExportErr(e instanceof Error ? e.message : 'Export failed')
    }
  }

  const handleDeleteGuest = async () => {
    if (!window.confirm('Permanently delete this guest workspace and all its investigations, evidence, and uploaded files? This cannot be undone.')) {
      return
    }
    setDeletingGuest(true)
    setExportErr('')
    try {
      await deleteGuestWorkspace()
      clear()
      navigate('/login')
    } catch (e) {
      setExportErr(e instanceof Error ? e.message : 'Could not delete guest workspace')
    } finally {
      setDeletingGuest(false)
    }
  }

  return <div className="page-stack">
    <div className="page-heading">
      <div>
        <h1>Settings</h1>
        <p>Manage your account, engine connection, sources and workspace data.</p>
      </div>
      <Badge>{platform.toUpperCase()} · {serverCfg.mode === 'server' ? 'SERVER MODE' : 'LOCAL MODE'}</Badge>
    </div>

    <nav className="settings-shortcuts" aria-label="Settings shortcuts">
      <a href="#connection">Connection</a>
      <a href="#diagnostics">Diagnostics</a>
      <a href="#storage">Storage</a>
      <Link to="/sources">Data sources</Link>
      <Link to="/search-fabric">Search providers</Link>
      {!hasEmbeddedAndroidBackend() && <Link to="/ai">AI assistance</Link>}
    </nav>

    <Card className="settings-section-card">
      <div className="card-heading"><h2>Appearance</h2></div>
      <label className="consent-line">
        <input type="checkbox" checked={startupMotion} onChange={(event) => {
          setStartupMotion(event.target.checked)
          try { localStorage.setItem(STARTUP_MOTION_KEY, event.target.checked ? 'on' : 'off') } catch { /* Storage is optional. */ }
        }}/>
        <span>Animate the ARGUS eye while the workspace loads</span>
      </label>
    </Card>

    <Card className="settings-section-card">
      <div className="card-heading">
        <div>
          <h2>Account &amp; session security</h2>
          <p>Current identity, session lifetime, and credential controls for this ARGUS backend instance.</p>
        </div>
        <Button size="sm" variant="secondary" onClick={() => void handleLogout()}>
          <LogOut size={14} /> Sign out
        </Button>
      </div>
      <div className="settings-kv-grid">
        <div><span>Session type</span><b>{isGuest ? 'Anonymous Guest Session' : 'Registered Account'}</b></div>
        <div><span>Identity</span><b className="mono">{isGuest ? 'Guest Investigator' : (user?.email || '—')}</b></div>
        <div><span>Role</span><b>{user?.role || '—'}</b></div>
        <div><span>Session expiry</span><b>{user?.session_expires_at ? new Date(user.session_expires_at).toLocaleString() : 'Active session'}</b></div>
      </div>
    </Card>

    {isGuest ? (
      <Card className="settings-section-card settings-guest-card">
        <div className="card-heading">
          <div>
            <h2>Guest workspace retention</h2>
            <p>
              Guest data is stored on this backend instance until{' '}
              <b>{user?.guest_expires_at ? new Date(user.guest_expires_at).toLocaleDateString() : 'expiry'}</b> and is not recoverable after deletion.
            </p>
          </div>
          <Badge className="status-warning">Temporary workspace</Badge>
        </div>
        {guestSummary && (
          <p className="muted">
            Current workspace: <b>{guestSummary.investigations_count}</b> investigation(s) ·{' '}
            <b>{guestSummary.evidence_count}</b> evidence record(s) · <b>{guestSummary.entities_count}</b> entities ·{' '}
            <b>{guestSummary.attachments_count}</b> attachment(s).
          </p>
        )}
        <div className="row-actions">
          <Button onClick={() => setShowConvert(true)}><UserPlus size={14} /> Convert to account</Button>
          <Button variant="secondary" onClick={() => void handleExportAll()}><Download size={14} /> Export guest workspace</Button>
          <Button variant="danger" onClick={() => void handleDeleteGuest()} disabled={deletingGuest}>
            <Trash2 size={14} /> {deletingGuest ? 'Deleting...' : 'Delete guest workspace'}
          </Button>
        </div>
      </Card>
    ) : (
      <Card className="settings-password-card">
        <div>
          <h2>Account password</h2>
          <p>Use a unique password (12+ characters with letters and numbers). ARGUS stores scrypt hashes and revokes old sessions upon rotation.</p>
        </div>
        <PasswordChangeForm />
      </Card>
    )}

    <Card id="connection" className="settings-section-card">
      <div className="card-heading">
        <div>
          <h2><Server size={16} style={{ display: 'inline', verticalAlign: '-2px' }} /> Server connection &amp; operating mode</h2>
          <p>Current endpoint: <code className="mono">{effectiveEndpoint}</code></p>
        </div>
        <Badge className={serverCfg.mode === 'server' ? 'status-running' : 'status-completed'}>
          {serverCfg.mode === 'server' ? 'Connected server' : 'Local workspace'}
        </Badge>
      </div>
      <ServerConnectionPanel onChanged={() => setServerVersion((v) => v + 1)} />
      {getPlatformKind() === 'android' && !hasEmbeddedAndroidBackend() && <TermuxBackendUpdate />}
    </Card>

    <div id="diagnostics"><RuntimeDiagnostics /></div>

    <div id="storage" className="settings-grid">
      <Card className="settings-card">
        <div className="settings-icon"><Database size={18}/></div>
        <div>
          <h3>Local storage, export &amp; backup</h3>
          <p>
            {platform === 'windows'
              ? 'Desktop mode stores SQLite, media uploads, and logs inside your Windows %APPDATA%\\ARGUS directory, separate from program binaries so upgrades preserve investigations.'
              : 'SQLite is the default storage engine (Termux & local desktop); PostgreSQL is supported for multi-user deployments.'}
          </p>
          <div className="row-actions" style={{ marginTop: 10 }}>
            <Button size="sm" variant="secondary" onClick={() => void handleExportAll()}><Download size={13} /> Export JSON backup</Button>
            <Link to="/investigations" className="text-link">Import bundle <ArrowUpRight size={12} /></Link>
          </div>
          {exportMsg && <div className="success-message" style={{ marginTop: 8 }}>{exportMsg}</div>}
          {exportErr && <div className="error-message" style={{ marginTop: 8 }}>{exportErr}</div>}
        </div>
      </Card>

      <Card className="settings-card">
        <div className="settings-icon"><Camera size={18}/></div>
        <div>
          <h3>Mobile &amp; device permissions</h3>
          <p>
            Camera and photo library permissions are requested only when uploading an image target. ARGUS never requests contacts,
            SMS, microphone, or background device GPS. Image geolocation inspects only EXIF/XMP metadata in user-supplied images.
          </p>
          <Badge className="status-completed">Least-privilege permissions</Badge>
        </div>
      </Card>

      <Card className="settings-card">
        <div className="settings-icon"><KeyRound size={18}/></div>
        <div>
          <h3>Provider credentials &amp; secrets</h3>
          <p>Integration keys (HIBP, NVD, OTX, Google OAuth, LLM endpoints) remain exclusively on the backend in <code>backend/.env</code> and are never exposed to clients or guests.</p>
          <Badge className="status-warning">Backend environment only</Badge>
        </div>
      </Card>

      <Card className="settings-card">
        <div className="settings-icon"><Laptop size={18}/></div>
        <div>
          <h3>About ARGUS &amp; appearance</h3>
          <p>
            ARGUS Intelligence Platform v0.2.0 ({platform} client). Honors OS reduced-motion preferences and maintains strict passive-OSINT boundaries.
          </p>
          <div className="row-actions" style={{ marginTop: 8 }}>
            <Badge className="status-completed">Passive OSINT</Badge>
            <Badge><Smartphone size={11} /> Cross-platform</Badge>
          </div>
        </div>
      </Card>
    </div>

    {showConvert && <GuestConversionModal onClose={() => setShowConvert(false)} />}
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
