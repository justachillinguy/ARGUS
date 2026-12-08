import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Radar, Search, ShieldAlert } from 'lucide-react'
import { api } from '../lib/api'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'

type Candidate = { id: number; source: string; title: string; url: string; summary: string; metadata: Record<string, any>; assessment: { metadata_signal_score: number | null; signals: string[]; limitations: string[] }; review_state: string; review_note: string; discovered_at: string; execution_enabled: false }

export function ProviderScoutPage() {
  const [query, setQuery] = useState('')
  const [sources, setSources] = useState<string[]>(['github'])
  const [confirmed, setConfirmed] = useState(false)
  const client = useQueryClient()
  const status = useQuery({ queryKey: ['provider-scout-status'], queryFn: () => api<any>('/api/v1/provider-scout/status') })
  const candidates = useQuery({ queryKey: ['provider-scout-candidates'], queryFn: () => api<{items: Candidate[]}>('/api/v1/provider-scout/candidates') })
  const search = useMutation({
    mutationFn: () => api<any>('/api/v1/provider-scout/search', { method: 'POST', body: JSON.stringify({ query: query.trim(), sources, confirm_external_search: confirmed }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['provider-scout-candidates'] }),
    onSettled: () => setConfirmed(false),
  })
  const review = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: 'reviewed' | 'rejected' }) => api(`/api/v1/provider-scout/candidates/${id}`, { method: 'PATCH', body: JSON.stringify({ decision, note: decision === 'reviewed' ? 'Manually reviewed; no adapter authorization implied.' : 'Rejected during manual review.' }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['provider-scout-candidates'] }),
  })
  const toggle = (source: string) => setSources((current) => current.includes(source) ? current.filter((x) => x !== source) : [...current, source])
  const submit = (event: FormEvent) => { event.preventDefault(); search.mutate() }

  return <div className="page-stack provider-scout-page">
    <div className="page-heading"><div><div className="eyebrow">TRANSPARENT SOURCE DISCOVERY</div><h1>Provider Scout</h1><p>Find candidate repositories and indexed sources for analyst review. Discovery never installs or runs a provider.</p></div><Badge className="status-warning">Recommendation only</Badge></div>
    <Card className="provider-scout-search">
      <div className="card-heading"><div><h2><Radar size={15}/> Search potential sources</h2><p>Use generic capability terms. Do not submit investigation targets, personal data, or confidential material.</p></div></div>
      <form onSubmit={submit} onChange={(event) => { if (!(event.target as HTMLElement).closest('.scout-consent')) setConfirmed(false) }}>
        <label className="scout-query-label">Search phrase<input className="input" value={query} onChange={(e) => setQuery(e.target.value)} minLength={2} maxLength={160} placeholder="e.g. public social profile API client" required /></label>
        <div className="scout-source-list">
          <label><input type="checkbox" checked={sources.includes('github')} onChange={() => toggle('github')}/> GitHub repository search <small>Public REST API · unauthenticated limits · health not checked</small></label>
          <label className={!status.data?.sources?.find((x: any) => x.id === 'searxng')?.configured ? 'disabled' : ''}><input type="checkbox" checked={sources.includes('searxng')} disabled={!status.data?.sources?.find((x: any) => x.id === 'searxng')?.configured} onChange={() => toggle('searxng')}/> Self-hosted SearXNG <small>{status.data?.sources?.find((x: any) => x.id === 'searxng')?.configured ? 'Configured · health not checked · upstream engines/costs are operator-defined' : 'Optional · configure SEARXNG_URL on the backend'}</small></label>
          <label className="disabled"><input type="checkbox" checked={false} disabled /> Brave web search <small>Disabled until per-user paid-provider spend ceilings are enforceable; a configured API key is not used.</small></label>
        </div>
        <label className="consent-line scout-consent"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)}/><span>I authorize sending this exact phrase and selected source names to those providers. It may reveal investigation context; review retention, terms, usage limits and possible upstream charges first.</span></label>
        <Button type="submit" disabled={query.trim().length < 2 || !sources.length || !confirmed || search.isPending}><Search size={14}/>{search.isPending ? 'Searching…' : 'Discover candidates'}</Button>
      </form>
      {search.error && <div className="error-message">{(search.error as Error).message}</div>}
      {search.data?.outcomes && <div className="scout-outcomes">{Object.entries(search.data.outcomes).map(([name, result]: [string, any]) => <Badge key={name} className={result.status === 'completed' ? 'status-completed' : 'status-warning'}>{name}: {result.status === 'completed' ? `${result.candidates} found` : `${result.code} · ${result.message}`}</Badge>)}<small>{search.data.note}</small></div>}
    </Card>
    <Card className="notice-card scout-safety"><ShieldAlert size={18}/><div><b>Evaluation is not approval or execution</b><p>Metadata-based signals are not trust, legality, policy, or licensing ratings. Inspect candidate code and terms yourself. Marking an item “reviewed” only records your review; no adapter is loaded and no target is sent to that candidate.</p></div></Card>
    <div className="section-title"><div><h2>Persisted candidates</h2><p>Only metadata returned by the selected search provider is stored in your ARGUS account.</p></div><span>{candidates.data?.items?.length || 0} CANDIDATES</span></div>
    {candidates.error && <div className="error-message">{(candidates.error as Error).message}</div>}
    <div className="scout-candidate-list">{candidates.data?.items?.map((item) => <Card className="scout-candidate" key={item.id}>
      <div className="scout-candidate-head"><div><Badge>{item.source}</Badge> <Badge className={item.review_state === 'rejected' ? 'status-failed' : item.review_state === 'reviewed' ? 'status-completed' : 'status-warning'}>{item.review_state.replace('_', ' ')}</Badge></div><a href={item.url} target="_blank" rel="noreferrer">Open original <ExternalLink size={13}/></a></div>
      <h3>{item.title}</h3><p>{item.summary || 'No description supplied by search provider.'}</p>
      {item.assessment.metadata_signal_score !== null && <div className="scout-score">Metadata signal score <b>{item.assessment.metadata_signal_score}/50</b> <small>heuristic only</small></div>}
      <div className="scout-signals">{item.assessment.signals.map((signal) => <Badge key={signal}>{signal}</Badge>)}</div>
      <details><summary>Metadata & limitations</summary><pre>{JSON.stringify(item.metadata, null, 2)}</pre><ul>{item.assessment.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}</ul></details>
      {item.review_note && <p className="scout-review-note">Review: {item.review_note}</p>}
      {item.review_state === 'pending' && <div className="scout-review-actions"><Button variant="secondary" onClick={() => review.mutate({ id: item.id, decision: 'reviewed' })}>Mark reviewed</Button><Button variant="ghost" onClick={() => review.mutate({ id: item.id, decision: 'rejected' })}>Reject candidate</Button></div>}
      <small className="scout-discovered">Discovered {new Date(item.discovered_at).toLocaleString()} · execution disabled</small>
    </Card>)}</div>
    {!candidates.data?.items?.length && !candidates.isLoading && <Card className="empty-inline">No candidates yet. Searches are always user initiated and require external-search confirmation.</Card>}
  </div>
}
