import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, Search, ShieldAlert } from 'lucide-react'
import { api } from '../lib/api'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'

type SearchHit = { title: string; url: string; canonical_url: string; description: string; providers: string[]; engines: string[]; search_position: number; published_at: string | null; relevance: number; domain: string; language: string | null; retrieved_at: string; verification_status: string; independent_sources: number }
type Provider = { id: string; name: string; configured: boolean; implementation: string; runtime_health: string; cost_mode: string; operations: string[]; supports: string[] }

export function SearchFabricPage() {
  const [query, setQuery] = useState('')
  const [providers, setProviders] = useState<string[]>(['auto'])
  const [queryKind, setQueryKind] = useState('general')
  const [domains, setDomains] = useState('')
  const [language, setLanguage] = useState('')
  const [region, setRegion] = useState('')
  const [timeRange, setTimeRange] = useState('')
  const [safeSearch, setSafeSearch] = useState(1)
  const [page, setPage] = useState(1)
  const [limit, setLimit] = useState(20)
  const [confirmed, setConfirmed] = useState(false)
  const client = useQueryClient()
  const catalog = useQuery({ queryKey: ['search-fabric-providers'], queryFn: () => api<any>('/api/v1/search-fabric/providers') })
  const history = useQuery({ queryKey: ['search-fabric-runs'], queryFn: () => api<any>('/api/v1/search-fabric/runs?limit=12') })
  const search = useMutation({
    mutationFn: () => api<any>('/api/v1/search-fabric/search', { method: 'POST', body: JSON.stringify({
      query: query.trim(), providers, query_kind: queryKind, site_domains: domains.split(/[\s,]+/).filter(Boolean),
      language, region, time_range: timeRange, safe_search: safeSearch, page, limit, confirm_external_search: confirmed,
    }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['search-fabric-runs'] }),
    onSettled: () => setConfirmed(false),
  })
  const loadRun = useMutation({ mutationFn: (id: number) => api<any>(`/api/v1/search-fabric/runs/${id}`), onSuccess: (value) => search.reset() })
  const current = loadRun.data || search.data
  const providerList: Provider[] = catalog.data?.providers || []
  const toggleProvider = (provider: string) => {
    setProviders((current) => current.includes(provider) ? current.filter((value) => value !== provider) : [...current.filter((value) => value !== 'auto'), provider])
    setConfirmed(false)
  }
  const chooseAuto = () => { setProviders(['auto']); setConfirmed(false) }
  const submit = (event: FormEvent) => { event.preventDefault(); loadRun.reset(); search.mutate() }

  return <div className="page-stack search-fabric-page">
    <div className="page-heading"><div><div className="eyebrow">FREE-FIRST, CONSENT-GATED SEARCH</div><h1>Search Fabric</h1><p>Search through explicitly selected, configured indexes. Search-index hits are leads—not fetched pages or verified evidence.</p></div><Badge className="status-completed">Paid auto-fallback off</Badge></div>
    <Card className="search-fabric-form-card">
      <form className="search-fabric-form" onSubmit={submit} onChange={(event) => { if (!(event.target as HTMLElement).closest('.search-fabric-consent')) setConfirmed(false) }}>
        <label className="search-fabric-query"><span>Search query</span><div><Search size={17}/><input value={query} onChange={(event) => setQuery(event.target.value)} minLength={2} maxLength={500} placeholder="Search public web references or GitHub repositories" required /></div></label>
        <div className="search-fabric-grid">
          <label><span>Intent</span><select className="input" value={queryKind} onChange={(event) => setQueryKind(event.target.value)}>{['general','username','social','comment','domain','developer','repository','application'].map((kind) => <option key={kind} value={kind}>{kind}</option>)}</select></label>
          <label><span>Language</span><input className="input" maxLength={16} value={language} onChange={(event) => setLanguage(event.target.value)} placeholder="en or en-US" /></label>
          <label><span>Region</span><input className="input" maxLength={2} value={region} onChange={(event) => setRegion(event.target.value)} placeholder="PT" /></label>
          <label><span>Time range</span><select className="input" value={timeRange} onChange={(event) => setTimeRange(event.target.value)}><option value="">Any / unsupported by some engines</option><option value="day">Past day</option><option value="month">Past month</option><option value="year">Past year</option></select></label>
          <label><span>Safe search</span><select className="input" value={safeSearch} onChange={(event) => setSafeSearch(Number(event.target.value))}><option value={0}>Off</option><option value={1}>Moderate</option><option value={2}>Strict</option></select></label>
          <label><span>Page</span><input className="input" type="number" min={1} max={10} value={page} onChange={(event) => setPage(Number(event.target.value))} /></label>
          <label><span>Results</span><select className="input" value={limit} onChange={(event) => setLimit(Number(event.target.value))}>{[10,20,30,50].map((value) => <option key={value}>{value}</option>)}</select></label>
          <label className="search-fabric-domains"><span>Restrict to domains (comma or space separated)</span><input className="input" value={domains} onChange={(event) => setDomains(event.target.value)} placeholder="example.org, docs.example.net" /></label>
        </div>
        <div className="search-provider-picker"><div className="search-provider-picker-head"><b>Search providers</b><button type="button" className={providers.includes('auto') ? 'active' : ''} onClick={chooseAuto}>Auto plan</button></div>
          <div className="search-provider-options">{providerList.map((provider) => <label key={provider.id} className={!provider.configured ? 'not-configured' : ''}><input type="checkbox" disabled={!provider.configured} checked={providers.includes(provider.id)} onChange={() => toggleProvider(provider.id)} /><span><b>{provider.name}</b><small>{provider.implementation === 'existing Scout-only adapter' ? 'Paid provider not enabled in Search Fabric' : provider.cost_mode} · health {provider.runtime_health}</small></span></label>)}</div>
          <small className="search-provider-note">Auto selects GitHub only for repository/developer intent. SearXNG is never auto-selected because ARGUS cannot inspect its upstream engines or costs; review that configuration before selecting it explicitly. Provider failures are returned, not hidden by fallback.</small>
        </div>
        <label className="consent-line search-fabric-consent"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} /><span>I authorize sending this query and selected filters to the selected external provider(s). The query may disclose investigation details; review provider retention/terms and any upstream charges first (SearXNG engines are operator-defined).</span></label>
        <Button type="submit" disabled={query.trim().length < 2 || !providers.length || !confirmed || search.isPending}><Search size={14}/>{search.isPending ? 'Searching…' : 'Search selected providers'}</Button>
      </form>
      {search.error && <div className="error-message">{(search.error as Error).message}</div>}
    </Card>
    {current && <>
      <Card className="search-fabric-status"><div className="card-heading"><div><h2>Search plan & provider outcomes</h2><p>{current.plan?.join(' ') || `Run #${current.id}`} · {current.result_count} merged results · {current.verification_status}</p></div><Badge>{current.execution_mode || current.status}</Badge></div><div className="search-outcomes">{Object.entries(current.provider_outcomes || {}).map(([name, outcome]: [string, any]) => <Badge key={name} className={outcome.status === 'completed' ? 'status-completed' : 'status-warning'}>{name}: {outcome.status === 'completed' ? `${outcome.count} results` : `${outcome.code} · ${outcome.message}`}</Badge>)}</div><ul className="search-limitations">{current.limitations?.map((item: string) => <li key={item}>{item}</li>)}</ul></Card>
      <div className="search-fabric-results">{(current.results || []).map((hit: SearchHit, index: number) => <Card className="search-fabric-result" key={hit.canonical_url}><div className="search-result-index">{index + 1}</div><div className="search-result-main"><a href={hit.url} target="_blank" rel="noreferrer"><b>{hit.title}</b><ArrowUpRight size={13}/></a><small className="search-result-domain">{hit.domain}</small><p>{hit.description || 'No snippet returned by the index.'}</p><div className="search-result-provenance"><Badge>{hit.verification_status.replace(/_/g, ' ')}</Badge>{hit.providers.map((provider) => <Badge key={provider}>{provider}</Badge>)}{hit.engines.map((engine) => <Badge key={engine}>{engine}</Badge>)}<span>Rank {hit.search_position} · relevance {Math.round(hit.relevance * 100)}% · {hit.published_at || 'date unknown'}</span></div></div></Card>)}</div>
    </>}
    <Card className="search-fabric-history"><div className="card-heading"><div><h2>Recent searches</h2><p>Search history is private to your ARGUS account. Query text and normalized index references are persisted.</p></div><Badge>{history.data?.items?.length || 0} runs</Badge></div>{history.data?.items?.map((run: any) => <button key={run.id} className="search-history-row" onClick={() => { loadRun.mutate(run.id); search.reset() }}><span><b>{run.query}</b><small>{run.providers.join(', ')} · {new Date(run.created_at).toLocaleString()}</small></span><Badge className={run.status === 'completed' ? 'status-completed' : 'status-warning'}>{run.result_count} · {run.status}</Badge></button>)}</Card>
    <Card className="notice-card search-fabric-notice"><ShieldAlert size={18}/><div><b>Search results are untrusted references</b><p>Results are not fetched or independently verified. Multiple search engines indexing the same URL remain one publisher, not independent corroboration. No paid API is enabled through Search Fabric in this slice.</p></div></Card>
  </div>
}
