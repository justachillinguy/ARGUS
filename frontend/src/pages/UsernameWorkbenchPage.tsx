import { FormEvent, useMemo, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ArrowUpRight, Check, Copy, Download, ExternalLink, Fingerprint, WandSparkles } from 'lucide-react'
import { api } from '../lib/api'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'

type Platform = { id: string; name: string; compatible: boolean; profile_url: string | null; status: 'not_checked' }
type Candidate = { candidate: string; rank: number; similarity_score: number; score_note: string; reasons: string[]; status: 'not_checked'; platforms: Platform[] }
type Result = { seed: string; normalized_tokens: string[]; generated_count: number; limit: number; lookup_performed: false; notice: string; platforms: { id: string; name: string }[]; candidates: Candidate[] }

export function UsernameWorkbenchPage() {
  const [seed, setSeed] = useState('')
  const [aliases, setAliases] = useState('')
  const [limit, setLimit] = useState(60)
  const [platformFilter, setPlatformFilter] = useState('')
  const [typeFilter, setTypeFilter] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [result, setResult] = useState<Result | null>(null)
  const generate = useMutation({
    mutationFn: () => api<Result>('/api/v1/usernames/variants', { method: 'POST', body: JSON.stringify({ username: seed, limit, aliases: aliases.split(/[\n,]/).map((v) => v.trim()).filter(Boolean) }) }),
    onSuccess: setResult,
  })
  const candidates = useMemo(() => (result?.candidates || []).filter((item) => {
    const byPlatform = !platformFilter || item.platforms.some((p) => p.id === platformFilter && p.compatible)
    const byTransformation = !typeFilter || item.reasons.some((reason) => reason.toLowerCase().includes(typeFilter.toLowerCase()))
    return byPlatform && byTransformation
  }), [result, platformFilter, typeFilter])
  const submit = (event: FormEvent) => { event.preventDefault(); generate.mutate() }
  const copyAll = async () => {
    if (!result) return
    await navigator.clipboard?.writeText(result.candidates.map((item) => item.candidate).join('\n'))
    setCopied(true); window.setTimeout(() => setCopied(false), 1400)
  }
  const download = (format: 'json' | 'csv') => {
    if (!result) return
    const content = format === 'json'
      ? JSON.stringify(result, null, 2)
      : ['candidate,rank,similarity_score,compatible_platforms,reasons,status', ...result.candidates.map((item) => [item.candidate, item.rank, item.similarity_score, item.platforms.filter((p) => p.compatible).map((p) => p.name).join('|'), item.reasons.join('|'), item.status].map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(','))].join('\n')
    const blob = new Blob([content], { type: format === 'json' ? 'application/json' : 'text/csv;charset=utf-8' })
    const href = URL.createObjectURL(blob); const link = document.createElement('a'); link.href = href; link.download = `argus-username-candidates.${format}`; link.click(); URL.revokeObjectURL(href)
  }
  return <div className="page-stack username-workbench">
    <div className="page-heading"><div><div className="eyebrow">PUBLIC-IDENTIFIER RESEARCH · CANDIDATE GENERATION</div><h1>Username workbench</h1><p>Generate explainable, bounded handle candidates and check syntax against destination rules. Similarity is a review priority, not an identity score.</p></div><Badge>{result ? `${result.generated_count} candidates` : 'No lookup performed'}</Badge></div>
    <Card>
      <form onSubmit={submit} className="username-seed-form">
        <label className="username-seed-field"><span className="field-label">Seed username</span><input className="input" value={seed} onChange={(e) => setSeed(e.target.value)} required maxLength={100} placeholder="e.g. random_name_dev"/><small>Use only identifiers already in your authorized investigation scope.</small></label>
        <label><span className="field-label">Candidate budget</span><select className="input" value={limit} onChange={(e) => setLimit(Number(e.target.value))}>{[20, 40, 60, 80, 100].map((value) => <option key={value} value={value}>{value} max</option>)}</select></label>
        <label className="username-alias-field"><span className="field-label">Explicit aliases / supplied tokens (optional)</span><input className="input" value={aliases} onChange={(e) => setAliases(e.target.value)} placeholder="dev, alias — comma or newline separated"/><small>ARGUS does not invent birthdays, locations, or private details.</small></label>
        <Button type="submit" disabled={generate.isPending || !seed.trim()}><WandSparkles size={15}/>{generate.isPending ? 'Generating…' : 'Generate candidates'}</Button>
      </form>
      {generate.error && <div role="alert" className="error-message">{(generate.error as Error).message}</div>}
    </Card>
    {result && <>
      <div className="username-summary-grid">
        <Card><small>SEED</small><b className="mono">{result.seed}</b></Card><Card><small>PARSED TOKENS</small><b>{result.normalized_tokens.join(' · ')}</b></Card><Card><small>CANDIDATES</small><b>{result.generated_count} / {result.limit}</b></Card><Card><small>PROFILES CHECKED</small><b>0 <span>· not checked</span></b></Card>
      </div>
      <Card className="username-notice"><Fingerprint size={17}/><p>{result.notice}</p><Badge>Generation only</Badge></Card>
      <Card>
        <div className="username-results-head"><div><h2>Candidate review</h2><p>{candidates.length} shown · compatibility is syntax-only; profile availability has not been queried.</p></div><div className="row-actions"><Button variant="secondary" size="sm" onClick={copyAll}><Copy size={14}/>{copied ? 'Copied' : 'Copy all'}</Button><Button variant="secondary" size="sm" onClick={() => download('csv')}><Download size={14}/>CSV</Button><Button variant="secondary" size="sm" onClick={() => download('json')}><Download size={14}/>JSON</Button></div></div>
        <div className="username-filters"><label><span className="field-label">Compatible platform</span><select className="input" value={platformFilter} onChange={(e) => setPlatformFilter(e.target.value)}><option value="">All candidates</option>{result.platforms.map((platform) => <option key={platform.id} value={platform.id}>{platform.name}</option>)}</select></label><label><span className="field-label">Transformation reason contains</span><input className="input" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} placeholder="separator, prefix, alias…"/></label><div className="username-legend"><span><i className="state-dot state-unchecked"/>Not checked</span><span><i className="state-dot state-compatible"/>Syntax compatible</span><span><i className="state-dot state-invalid"/>Syntax incompatible</span></div></div>
        <div className="username-table-wrap"><table className="username-table"><thead><tr><th>RANK / CANDIDATE</th><th>STRING SIMILARITY</th><th>COMPATIBLE PLATFORMS</th><th>STATUS</th><th/></tr></thead><tbody>{candidates.map((item) => {
          const compatible = item.platforms.filter((p) => p.compatible)
          return <tr key={item.candidate}><td><button className="username-expand" onClick={() => setExpanded(expanded === item.candidate ? null : item.candidate)} aria-expanded={expanded === item.candidate}><span>#{item.rank}</span><b className="mono">{item.candidate}</b><small>{expanded === item.candidate ? 'Hide reasoning' : 'Why this candidate?'}</small></button>{expanded === item.candidate && <div className="username-reasons">{item.reasons.map((reason) => <span key={reason}>• {reason}</span>)}</div>}</td><td><div className="username-score"><span><i style={{ width: `${item.similarity_score * 100}%` }}/></span>{Math.round(item.similarity_score * 100)}%</div><small className="muted-copy">Not identity confidence</small></td><td><div className="username-platform-pills">{compatible.length ? compatible.map((p) => <a key={p.id} title={`Syntax compatible; availability not checked`} href={p.profile_url || undefined} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>{p.name}<ExternalLink size={10}/></a>) : <small>No syntax-compatible platforms</small>}</div></td><td><Badge className="status-pending">Not checked</Badge></td><td><button className="icon-btn" title="Expand candidate reasoning" onClick={() => setExpanded(expanded === item.candidate ? null : item.candidate)}><ArrowUpRight size={15}/></button></td></tr>
        })}</tbody></table>{!candidates.length && <div className="empty-inline">No candidates match these filters.</div>}</div>
        <p className="username-footnote">Opening a candidate link is a manual public-page navigation only. ARGUS does not automatically probe profile availability in this workbench. A public profile match is not proof of identity or account ownership.</p>
      </Card>
    </>}
  </div>
}
