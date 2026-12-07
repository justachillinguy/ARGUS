import { FormEvent, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Copy, ExternalLink, Search, Sparkles, Terminal, Check } from 'lucide-react'
import { api } from '../lib/api'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'

interface CompiledDork {
  id: string
  category: string
  title: string
  description: string
  severity: string
  compiled_query: string
  google_url: string
  duckduckgo_url: string
  bing_url: string
  github_url: string
}

interface PassiveSearchResult {
  query: string
  search_url: string
  google_url: string
  results: { title: string; url: string; hostname: string }[]
  warnings: string[]
}

export function DorksPage() {
  const [target, setTarget] = useState('example.com')
  const [targetType, setTargetType] = useState('domain')
  const [category, setCategory] = useState('')
  const [filterText, setFilterText] = useState('')
  const [copiedId, setCopiedId] = useState('')

  // Custom operator builder
  const [site, setSite] = useState('')
  const [inurl, setInurl] = useState('')
  const [intitle, setIntitle] = useState('')
  const [intext, setIntext] = useState('')
  const [filetype, setFiletype] = useState('')
  const [exact, setExact] = useState('')
  const [exclude, setExclude] = useState('')
  const [raw, setRaw] = useState('')
  const [builtDork, setBuiltDork] = useState<{ compiled_query: string; google_url: string; duckduckgo_url: string; bing_url: string } | null>(null)

  const [searchResults, setSearchResults] = useState<PassiveSearchResult | null>(null)

  const { data: invs } = useQuery({
    queryKey: ['investigations-for-dorks'],
    queryFn: () => api<{ id: number; title: string; target: string; target_type: string }[]>('/api/v1/investigations'),
  })

  const { data: dorksData, isLoading } = useQuery({
    queryKey: ['ghdb-dorks', target, targetType, category, filterText],
    queryFn: () => api<{ categories: string[]; total: number; items: CompiledDork[] }>(
      `/api/v1/dorks?target=${encodeURIComponent(target)}&target_type=${encodeURIComponent(targetType)}&category=${encodeURIComponent(category)}&q=${encodeURIComponent(filterText)}`,
    ),
  })

  const buildMutation = useMutation({
    mutationFn: () => api<{ compiled_query: string; google_url: string; duckduckgo_url: string; bing_url: string }>(
      '/api/v1/dorks/build',
      {
        method: 'POST',
        body: JSON.stringify({ site, inurl, intitle, intext, filetype, exact, exclude, raw }),
      },
    ),
    onSuccess: (res) => setBuiltDork(res),
  })

  const searchMutation = useMutation({
    mutationFn: (query: string) => api<PassiveSearchResult>(
      '/api/v1/dorks/search',
      { method: 'POST', body: JSON.stringify({ query, limit: 12 }) },
    ),
    onSuccess: (res) => setSearchResults(res),
  })

  const copyText = (id: string, text: string) => {
    navigator.clipboard?.writeText(text)
    setCopiedId(id)
    setTimeout(() => setCopiedId(''), 1500)
  }

  const submitCustomBuilder = (e: FormEvent) => {
    e.preventDefault()
    buildMutation.mutate()
  }

  return (
    <div className="page-stack">
      <div className="page-head">
        <div>
          <span className="eyebrow">GOOGLE HACKING DATABASE (GHDB) &amp; OSINT SEARCH</span>
          <h1>GHDB Dorks &amp; Google OSINT Workbench</h1>
          <p className="muted-copy">
            Target-aware Exploit-DB GHDB dorks (Drive/Docs, Play Store, People/GHunt, GitHub secrets, Pastes, Cloud buckets, Login portals, Exposed directories) plus custom operator builder and lawful passive search.
          </p>
        </div>
      </div>

      <Card>
        <div className="card-head">
          <div>
            <h3>Target GHDB Compiler</h3>
            <p className="muted-copy">Compile dorks tailored to a domain, email, handle, phone, or Android package</p>
          </div>
        </div>
        <div className="form-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '10px', marginBottom: '12px' }}>
          <div>
            <label className="field-label">Target</label>
            <input className="input" value={target} onChange={(e) => setTarget(e.target.value)} placeholder="example.com, @user, com.app..." />
          </div>
          <div>
            <label className="field-label">Target type</label>
            <select className="input" value={targetType} onChange={(e) => setTargetType(e.target.value)}>
              <option value="domain">Domain</option>
              <option value="email">Email</option>
              <option value="username">Username / Handle</option>
              <option value="url">URL</option>
              <option value="phone">Phone</option>
              <option value="ip">IP</option>
            </select>
          </div>
          <div>
            <label className="field-label">GHDB Category</label>
            <select className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">All Categories ({dorksData?.categories?.length || 0})</option>
              {(dorksData?.categories || []).map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div>
            <label className="field-label">Filter keyword</label>
            <input className="input" value={filterText} onChange={(e) => setFilterText(e.target.value)} placeholder="drive, env, login, git, play..." />
          </div>
          {invs && invs.length > 0 && (
            <div>
              <label className="field-label">Load from Investigation</label>
              <select
                className="input"
                defaultValue=""
                onChange={(e) => {
                  const chosen = invs.find((i) => String(i.id) === e.target.value)
                  if (chosen) {
                    setTarget(chosen.target)
                    setTargetType(chosen.target_type || 'domain')
                  }
                }}
              >
                <option value="">Select investigation...</option>
                {invs.slice(0, 25).map((inv) => (
                  <option key={inv.id} value={String(inv.id)}>{inv.title} ({inv.target})</option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div className="row-actions" style={{ marginBottom: '12px' }}>
          <Badge>{dorksData?.total || 0} compiled dorks</Badge>
        </div>

        {isLoading ? (
          <div className="muted-copy">Compiling GHDB dorks...</div>
        ) : (
          <div className="catalog-grid">
            {(dorksData?.items || []).map((d) => (
              <div key={d.id} className="catalog-item">
                <div className="catalog-item-main">
                  <div className="row-actions">
                    <b>{d.title}</b>
                    <Badge className={d.severity === 'high' ? 'status-failed' : d.severity === 'medium' ? 'status-warning' : 'status-pending'}>{d.severity}</Badge>
                    <Badge>{d.category}</Badge>
                  </div>
                  <small>{d.description}</small>
                  <code className="mono" style={{ fontSize: '11px', wordBreak: 'break-all' }}>{d.compiled_query}</code>
                </div>
                <div className="catalog-item-actions" style={{ flexWrap: 'wrap' }}>
                  <button type="button" className="pivot-btn" onClick={() => copyText(d.id, d.compiled_query)}>
                    {copiedId === d.id ? <Check size={10} /> : <Copy size={10} />} {copiedId === d.id ? 'Copied' : 'Copy'}
                  </button>
                  <a className="mini-link" href={d.google_url} target="_blank" rel="noreferrer">Google <ExternalLink size={10} /></a>
                  <a className="mini-link" href={d.duckduckgo_url} target="_blank" rel="noreferrer">DDG <ExternalLink size={10} /></a>
                  <button
                    type="button"
                    className="pivot-btn"
                    disabled={searchMutation.isPending}
                    onClick={() => searchMutation.mutate(d.compiled_query)}
                  >
                    <Search size={10} /> Passive Search
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card>
        <div className="card-head">
          <div>
            <h3>Custom Google Dork Operator Builder</h3>
            <p className="muted-copy">Construct custom site / inurl / intitle / intext / filetype / exclusion queries</p>
          </div>
        </div>
        <form onSubmit={submitCustomBuilder}>
          <div className="form-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '8px', marginBottom: '10px' }}>
            <input className="input" value={site} onChange={(e) => setSite(e.target.value)} placeholder="site: (e.g. drive.google.com)" />
            <input className="input" value={inurl} onChange={(e) => setInurl(e.target.value)} placeholder="inurl: (e.g. admin)" />
            <input className="input" value={intitle} onChange={(e) => setIntitle(e.target.value)} placeholder='intitle: (e.g. "index of")' />
            <input className="input" value={intext} onChange={(e) => setIntext(e.target.value)} placeholder="intext: (e.g. api_key)" />
            <input className="input" value={filetype} onChange={(e) => setFiletype(e.target.value)} placeholder="filetype: (e.g. pdf, env, sql)" />
            <input className="input" value={exact} onChange={(e) => setExact(e.target.value)} placeholder='"exact phrase"' />
            <input className="input" value={exclude} onChange={(e) => setExclude(e.target.value)} placeholder="exclude words (e.g. www test)" />
            <input className="input" value={raw} onChange={(e) => setRaw(e.target.value)} placeholder="extra raw operators" />
          </div>
          <div className="row-actions">
            <Button type="submit" size="sm" disabled={buildMutation.isPending}>
              <Terminal size={13} /> {buildMutation.isPending ? 'Building...' : 'Build Custom Dork'}
            </Button>
          </div>
        </form>
        {builtDork?.compiled_query && (
          <div className="scope-note" style={{ marginTop: '12px' }}>
            <span>COMPILED CUSTOM DORK</span>
            <code className="mono" style={{ display: 'block', margin: '6px 0', wordBreak: 'break-all' }}>{builtDork.compiled_query}</code>
            <div className="row-actions">
              <button type="button" className="pivot-btn" onClick={() => copyText('custom', builtDork.compiled_query)}>
                {copiedId === 'custom' ? <Check size={10} /> : <Copy size={10} />} Copy Query
              </button>
              <a className="mini-link" href={builtDork.google_url} target="_blank" rel="noreferrer">Open in Google <ExternalLink size={10} /></a>
              <a className="mini-link" href={builtDork.duckduckgo_url} target="_blank" rel="noreferrer">Open in DDG <ExternalLink size={10} /></a>
              <button type="button" className="pivot-btn" onClick={() => searchMutation.mutate(builtDork.compiled_query)}>
                <Sparkles size={10} /> Run Passive Search
              </button>
            </div>
          </div>
        )}
      </Card>

      {searchResults && (
        <Card>
          <div className="card-head">
            <div>
              <h3>Passive OSINT Search Results</h3>
              <p className="muted-copy">{searchResults.query}</p>
            </div>
          </div>
          {searchResults.warnings.length > 0 && (
            <div className="scope-note" style={{ marginBottom: '10px' }}>
              {searchResults.warnings.map((w, i) => <div key={i}>{w}</div>)}
            </div>
          )}
          <div className="row-actions" style={{ marginBottom: '10px' }}>
            <a className="mini-link" href={searchResults.google_url} target="_blank" rel="noreferrer">Open Query Directly in Google <ExternalLink size={11} /></a>
          </div>
          {searchResults.results.length === 0 ? (
            <div className="muted-copy">No passive index snippets returned directly; open the Google Search link above manually in your browser.</div>
          ) : (
            <div className="catalog-grid">
              {searchResults.results.map((r, idx) => (
                <div key={`${r.url}-${idx}`} className="catalog-item">
                  <div className="catalog-item-main">
                    <b>{r.title}</b>
                    <small>{r.hostname}</small>
                    <code className="mono" style={{ fontSize: '11px', wordBreak: 'break-all' }}>{r.url}</code>
                  </div>
                  <div className="catalog-item-actions">
                    <a className="mini-link" href={r.url} target="_blank" rel="noreferrer">Open <ExternalLink size={10} /></a>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}
    </div>
  )
}
