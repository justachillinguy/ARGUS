import { FormEvent, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, Binary, Clock, Copy, Download, ExternalLink, FileCode2, FileText, GitCompare,
  Globe2, Layers, Network, RefreshCw, Search, ShieldCheck, Sparkles, Upload,
} from 'lucide-react'
import {
  api, downloadReport, ExtractedAttributeItem, IntelligenceRecordItem, Investigation,
} from '../lib/api'
import { Card } from './ui/Card'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { EmptyState } from './EmptyState'
import { usesEmbeddedAndroidBackend } from '../lib/platform'

type IntelSection =
  | 'overview'
  | 'attributes'
  | 'original'
  | 'decoded'
  | 'encoding'
  | 'urls'
  | 'relationships'
  | 'timeline'
  | 'evidence'
  | 'ai'

export function IntelligenceEnginePanel({ investigationId }: { investigationId?: number }) {
  const queryClient = useQueryClient()
  const embedded = usesEmbeddedAndroidBackend()
  const mobileTextLimit = 256 * 1024
  const [selectedInvId, setSelectedInvId] = useState<string>(investigationId ? String(investigationId) : '')
  const [activeRecordId, setActiveRecordId] = useState<number | null>(null)
  const [section, setSection] = useState<IntelSection>('overview')

  // Ingest / Preview form state
  const [title, setTitle] = useState('')
  const [platform, setPlatform] = useState('GitHub / API')
  const [sourceUrl, setSourceUrl] = useState('')
  const [sourceKey, setSourceKey] = useState('')
  const [sourceTimestamp, setSourceTimestamp] = useState('')
  const [format, setFormat] = useState<'auto' | 'json' | 'html' | 'xml' | 'markdown' | 'csv' | 'text'>('auto')
  const [rawContent, setRawContent] = useState('')
  const [previewResult, setPreviewResult] = useState<any>(null)
  const [fileError, setFileError] = useState('')

  // Attribute table filtering, sorting, pagination
  const [attrQuery, setAttrQuery] = useState('')
  const [attrTypeFilter, setAttrTypeFilter] = useState('all')
  const [attrSort, setAttrSort] = useState<'confidence' | 'field' | 'type'>('confidence')
  const [attrPage, setAttrPage] = useState(0)
  const [copiedKey, setCopiedKey] = useState('')
  const [aiNoteReply, setAiNoteReply] = useState<any>(null)

  const { data: invsData } = useQuery({
    queryKey: ['investigations'],
    queryFn: () => api<{ items: Investigation[] }>('/api/v1/investigations'),
    enabled: !investigationId,
  })
  const effectiveInvId = investigationId || (selectedInvId ? Number(selectedInvId) : invsData?.items?.[0]?.id)

  const { data: recordsData } = useQuery({
    queryKey: ['intel-records', effectiveInvId],
    queryFn: () => api<{ items: IntelligenceRecordItem[] }>(`/api/v1/investigations/${effectiveInvId}/intelligence`),
    enabled: !!effectiveInvId,
  })

  const records = recordsData?.items || []
  const currentRecordId = activeRecordId ?? records[0]?.id ?? null

  const { data: record } = useQuery({
    queryKey: ['intel-record', currentRecordId],
    queryFn: () => api<IntelligenceRecordItem>(`/api/v1/intelligence/${currentRecordId}`),
    enabled: !!currentRecordId,
  })

  const { data: recRels } = useQuery({
    queryKey: ['intel-rels', currentRecordId],
    queryFn: () => api<{ items: any[] }>(`/api/v1/intelligence/${currentRecordId}/relationships`),
    enabled: !!currentRecordId && section === 'relationships',
  })

  const { data: recTimeline } = useQuery({
    queryKey: ['intel-timeline', currentRecordId],
    queryFn: () => api<{ versions: any[]; historical_diff: any }>(`/api/v1/intelligence/${currentRecordId}/timeline`),
    enabled: !!currentRecordId && section === 'timeline',
  })

  const { data: recEvidence } = useQuery({
    queryKey: ['intel-evidence', currentRecordId],
    queryFn: () => api<any>(`/api/v1/intelligence/${currentRecordId}/evidence`),
    enabled: !!currentRecordId && section === 'evidence',
  })

  const invalidateAll = (newId?: number) => {
    if (newId) setActiveRecordId(newId)
    queryClient.invalidateQueries({ queryKey: ['intel-records', effectiveInvId] })
    queryClient.invalidateQueries({ queryKey: ['intel-record', newId || currentRecordId] })
    queryClient.invalidateQueries({ queryKey: ['intel-rels', newId || currentRecordId] })
    queryClient.invalidateQueries({ queryKey: ['intel-timeline', newId || currentRecordId] })
    queryClient.invalidateQueries({ queryKey: ['intel-evidence', newId || currentRecordId] })
    if (effectiveInvId) queryClient.invalidateQueries({ queryKey: ['investigation', effectiveInvId] })
  }

  const analyzePreview = useMutation({
    mutationFn: () =>
      api('/api/v1/intelligence/analyze', {
        method: 'POST',
        body: JSON.stringify({ content: rawContent, content_format: format, source_platform: platform, source_url: sourceUrl }),
      }),
    onSuccess: (res) => setPreviewResult(res),
  })

  const ingest = useMutation({
    mutationFn: () =>
      api<IntelligenceRecordItem>('/api/v1/intelligence/ingest', {
        method: 'POST',
        body: JSON.stringify({
          investigation_id: effectiveInvId || null,
          title: title.trim() || `${platform} Record`,
          raw_content: rawContent,
          content_format: format,
          source_platform: platform,
          source_url: sourceUrl,
          source_key: sourceKey,
          source_timestamp: sourceTimestamp || null,
          correlate: true,
        }),
      }),
    onSuccess: (res) => {
      setPreviewResult(null)
      setSelectedInvId(String(res.investigation_id))
      invalidateAll(res.id)
      setSection('overview')
    },
  })

  const reprocess = useMutation({
    mutationFn: () => api<IntelligenceRecordItem>(`/api/v1/intelligence/${currentRecordId}/reprocess`, { method: 'POST' }),
    onSuccess: (res) => invalidateAll(res.id),
  })

  const correlateNow = useMutation({
    mutationFn: (enrichUrls: boolean) =>
      api('/api/v1/intelligence/correlate', {
        method: 'POST',
        body: JSON.stringify({ investigation_id: record?.investigation_id || effectiveInvId, record_ids: currentRecordId ? [currentRecordId] : [], enrich_urls: enrichUrls }),
      }),
    onSuccess: () => invalidateAll(),
  })

  const runAiSummary = useMutation({
    mutationFn: () =>
      api(`/api/v1/investigations/${record?.investigation_id || effectiveInvId}/analyst`, {
        method: 'POST',
        body: JSON.stringify({
          question: `Summarize extracted attributes, decoded payloads, extracted URLs, contradictions, and next pivots for intelligence record #${currentRecordId}.`,
        }),
      }),
    onSuccess: (res) => setAiNoteReply(res),
  })

  const copyText = (key: string, val: string) => {
    navigator.clipboard?.writeText(val)
    setCopiedKey(key)
    setTimeout(() => setCopiedKey(''), 1400)
  }

  const downloadRecordJson = () => {
    if (!record) return
    const blob = new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `argus-intel-record-${record.id}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const attributes: ExtractedAttributeItem[] = record?.attributes || []
  const semanticTypes = useMemo(() => Array.from(new Set(attributes.map((a) => a.semantic_type))).sort(), [attributes])
  const filteredAttrs = useMemo(() => {
    const q = attrQuery.trim().toLowerCase()
    const list = attributes.filter((a) => {
      if (attrTypeFilter !== 'all' && a.semantic_type !== attrTypeFilter) return false
      if (!q) return true
      return `${a.original_field_name} ${a.normalized_field_name} ${a.original_value} ${a.normalized_value} ${a.semantic_type} ${a.extraction_method}`.toLowerCase().includes(q)
    })
    list.sort((a, b) => {
      if (attrSort === 'field') return a.normalized_field_name.localeCompare(b.normalized_field_name)
      if (attrSort === 'type') return a.semantic_type.localeCompare(b.semantic_type)
      return b.confidence - a.confidence
    })
    return list
  }, [attributes, attrQuery, attrTypeFilter, attrSort])

  const pageSize = 15
  const pageAttrs = filteredAttrs.slice(attrPage * pageSize, (attrPage + 1) * pageSize)
  const totalPages = Math.max(1, Math.ceil(filteredAttrs.length / pageSize))

  const encoding = record?.encoding_analysis || previewResult?.encoding_analysis || {}
  const stats = encoding.statistics || {}
  const candidates = encoding.candidates || []
  const urls = record?.extracted_urls || previewResult?.extracted_urls || []
  const histDiff = record?.historical_diff || {}

  const submitIngest = (e: FormEvent) => {
    e.preventDefault()
    if (rawContent.trim() && (!embedded || effectiveInvId)) ingest.mutate()
  }

  return (
    <div className="page-stack">
      <Card className="evidence-card">
        <div className="card-heading">
          <div>
            <h2><Binary size={16}/> Universal Intelligence Ingestion, Decoding &amp; Extraction</h2>
            <p>{embedded ? 'Analyze pasted or uploaded evidence on-device. Open a case to save it. Extracted links are not fetched.'
              : 'Ingest JSON, HTML, XML, Markdown, CSV, API responses, or obfuscated text. Preserves raw evidence immutably while decoding, classifying roles, extracting URLs, and tracking historical diffs.'}</p>
          </div>
          {!investigationId && invsData?.items && (
            <select className="input" style={{ maxWidth: '280px' }} value={effectiveInvId || ''} onChange={(e) => { setSelectedInvId(e.target.value); setActiveRecordId(null) }}>
              <option value="">{embedded ? 'Select an existing case' : 'Auto-create workspace on ingest'}</option>
              {invsData.items.map((inv) => <option key={inv.id} value={inv.id}>{inv.title} ({inv.target})</option>)}
            </select>
          )}
        </div>

        {fileError && <p className="form-error" role="alert">{fileError}</p>}
        {embedded && !effectiveInvId && <p>Create a case in Investigations before saving evidence. Preview still works here.</p>}
        <form className="modal-form" onSubmit={submitIngest}>
          <div className="intel-ingest-grid">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Record title (e.g. Play Store Listing v2)" />
            <Input value={platform} onChange={(e) => setPlatform(e.target.value)} placeholder="Source platform (e.g. Google Play, GitHub)" />
            <select className="input" value={format} onChange={(e) => setFormat(e.target.value as any)}>
              <option value="auto">Auto-detect format</option>
              <option value="json">JSON</option>
              <option value="html">HTML</option>
              <option value="xml">XML</option>
              <option value="markdown">Markdown</option>
              <option value="csv">CSV</option>
              <option value="text">Plain Text</option>
            </select>
            <Input value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="Source URL (optional)" />
            <Input value={sourceKey} onChange={(e) => setSourceKey(e.target.value)} placeholder="Source Key for historical tracking (e.g. play:com.app)" />
            <Input value={sourceTimestamp} onChange={(e) => setSourceTimestamp(e.target.value)} placeholder="Source updated timestamp (ISO, optional)" />
          </div>

          <textarea
            className="input textarea mono"
            rows={5}
            maxLength={embedded ? mobileTextLimit : undefined}
            value={rawContent}
            onChange={(e) => setRawContent(e.target.value)}
            placeholder='Paste any structured or unstructured payload: JSON, nested API responses, HTML, XML, CSV, Base64/Hex/ROT13/URL-encoded strings, defanged URLs (hxxps://example[.]com), developer metadata...'
          />

          <div className="row-actions" style={{ justifyContent: 'space-between' }}>
            <div className="row-actions">
              <label className="pivot-btn">
                <Upload size={11}/> Load file
                <input type="file" accept=".json,.txt,.html,.xml,.md,.csv" hidden onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; if (embedded && f.size > mobileTextLimit) { setFileError('Choose a text file no larger than 256 KiB.'); return } setFileError(''); setRawContent(await f.text()); if (!title) setTitle(f.name) }}/>
              </label>
              <Button type="button" size="sm" variant="secondary" disabled={!rawContent.trim() || analyzePreview.isPending} onClick={() => analyzePreview.mutate()}>
                <Sparkles size={12}/> {analyzePreview.isPending ? 'Analyzing...' : 'Preview decode & extract'}
              </Button>
            </div>
            <Button type="submit" size="sm" disabled={!rawContent.trim() || ingest.isPending || (embedded && !effectiveInvId)}>
              <Layers size={12}/> {ingest.isPending ? 'Ingesting & correlating...' : 'Ingest, store evidence & correlate'}
            </Button>
          </div>
          {(ingest.error || analyzePreview.error) && (
            <div className="error-message">{(ingest.error as Error)?.message || (analyzePreview.error as Error)?.message}</div>
          )}
        </form>
      </Card>

      {records.length > 0 && (
        <div className="targets-strip">
          <b style={{ fontSize: '11px' }}>Ingested Records ({records.length}):</b>
          {records.map((r) => (
            <button key={r.id} type="button" className={`pivot-btn ${currentRecordId === r.id ? 'active' : ''}`} onClick={() => { setActiveRecordId(r.id); setAttrPage(0) }}>
              #{r.id} · {r.title} (v{r.version})
            </button>
          ))}
        </div>
      )}

      {!record && !previewResult ? (
        <Card><EmptyState icon={<Binary size={22}/>} title="No intelligence record selected" description="Paste JSON, HTML, CSV, or obfuscated text above to preview decoding or ingest into the evidence ledger."/></Card>
      ) : (
        <>
          <div className="workspace-tabs">
            {([
              ['overview', '1. Overview'],
              ['attributes', `2. Extracted Attributes (${record ? attributes.length : (previewResult?.attributes?.length || 0)})`],
              ['original', '3. Original Content'],
              ['decoded', `4. Decoded Content (${candidates.length})`],
              ['encoding', '5. Encoding Analysis'],
              ['urls', `6. Extracted URLs (${urls.length})`],
              ['relationships', '7. Relationships'],
              ['timeline', '8. Historical Timeline'],
              ['evidence', '9. Evidence Ledger'],
              ['ai', '10. AI Analysis'],
            ] as [IntelSection, string][]).filter(([k]) => !embedded || k !== 'ai').map(([k, label]) => (
              <button key={k} className={section === k ? 'active' : ''} onClick={() => setSection(k)}>{label}</button>
            ))}
          </div>

          {section === 'overview' && (
            <Card className="evidence-card">
              <div className="card-heading">
                <div>
                  <h2>{record ? record.title : 'Stateless Preview Analysis'}</h2>
                  <p>
                    Format: <b className="mono">{record?.content_format || previewResult?.content_format}</b> · Language: <b className="mono">{record?.language || previewResult?.language}</b>
                    {record ? ` · Version v${record.version} · Evidence E${record.evidence_id ?? '—'}` : ''}
                  </p>
                </div>
                {record && (
                  <div className="row-actions">
                    <Button size="sm" variant="secondary" onClick={() => reprocess.mutate()} disabled={reprocess.isPending}><RefreshCw size={12}/> Reprocess</Button>
                    <Button size="sm" variant="secondary" onClick={() => correlateNow.mutate(!embedded)} disabled={correlateNow.isPending}><Globe2 size={12}/> {embedded ? 'Correlate locally' : 'Enrich URLs & Correlate'}</Button>
                    <Button size="sm" variant="secondary" onClick={downloadRecordJson}><Download size={12}/> JSON</Button>
                    <Button size="sm" variant="secondary" onClick={() => downloadReport(record.investigation_id, 'md').catch((e) => alert(e.message))}><Download size={12}/> MD</Button>
                    <Button size="sm" variant="secondary" onClick={() => downloadReport(record.investigation_id, 'pdf').catch((e) => alert(e.message))}><Download size={12}/> PDF</Button>
                  </div>
                )}
              </div>

              <div className="stats-grid workspace-stats">
                <div className="card mini-stat"><span>Extracted Attributes</span><b>{record ? attributes.length : (previewResult?.attributes?.length || 0)}</b></div>
                <div className="card mini-stat"><span>Decoding Candidates</span><b>{candidates.length}</b></div>
                <div className="card mini-stat"><span>Extracted URLs</span><b>{urls.length}</b></div>
                <div className="card mini-stat"><span>Entropy</span><b>{stats.entropy ?? 0}</b></div>
              </div>

              {record && (
                <div className="breach-kv-grid" style={{ marginTop: '12px' }}>
                  <div><span>Collection Timestamp (ARGUS)</span><b className="mono">{record.collection_timestamp ? new Date(record.collection_timestamp).toLocaleString() : '—'}</b></div>
                  <div><span>Source Timestamp (Original)</span><b className="mono">{record.source_timestamp ? new Date(record.source_timestamp).toLocaleString() : 'Not provided by source'}</b></div>
                  <div><span>Source Reliability</span><b>{Math.round((record.source_reliability || 0) * 100)}%</b></div>
                  <div><span>Extraction Confidence</span><b>{Math.round((record.extraction_confidence || 0) * 100)}%</b></div>
                  <div><span>SHA-256 Raw Hash</span><b className="mono">{record.raw_hash.slice(0, 24)}...</b></div>
                  <div><span>Duplicate Fields Flagged</span><b>{record.analysis?.duplicate_count ?? 0}</b></div>
                </div>
              )}

              {(record?.analysis?.internal_conflicts?.length > 0 || previewResult?.internal_conflicts?.length > 0) && (
                <div className="disambig-box" style={{ marginTop: '12px' }}>
                  <b><AlertTriangle size={13}/> Internal Semantic Contradictions</b>
                  {(record?.analysis?.internal_conflicts || previewResult?.internal_conflicts).map((c: any, idx: number) => (
                    <small key={idx}>Field <code>{c.field}</code>: {c.explanation} ({(c.distinct_values || []).join(' vs ')})</small>
                  ))}
                </div>
              )}
            </Card>
          )}

          {section === 'attributes' && (
            <Card className="evidence-card">
              <div className="card-heading">
                <div><h2>Dynamic Extracted Attributes</h2><p>Schema-less normalized attribute table preserving original field names, values, timestamps, and extraction provenance.</p></div>
                <Badge>{filteredAttrs.length} attributes</Badge>
              </div>
              <div className="search-filters-row" style={{ marginBottom: '12px' }}>
                <div className="search-input"><Search size={14}/><Input value={attrQuery} onChange={(e) => { setAttrQuery(e.target.value); setAttrPage(0) }} placeholder="Filter fields, normalized values, methods..."/></div>
                <select className="input" value={attrTypeFilter} onChange={(e) => { setAttrTypeFilter(e.target.value); setAttrPage(0) }}>
                  <option value="all">All semantic types</option>
                  {semanticTypes.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
                <select className="input" value={attrSort} onChange={(e) => setAttrSort(e.target.value as any)}>
                  <option value="confidence">Sort: Confidence</option>
                  <option value="field">Sort: Field Name</option>
                  <option value="type">Sort: Semantic Type</option>
                </select>
              </div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>ORIGINAL FIELD → NORMALIZED</th><th>SEMANTIC ROLE</th><th>ORIGINAL VALUE</th><th>NORMALIZED VALUE</th><th>METHOD</th><th>CONF</th><th>COPY</th></tr></thead>
                  <tbody>
                    {(record ? pageAttrs : (previewResult?.attributes || []).slice(0, 40)).map((a: ExtractedAttributeItem, idx: number) => (
                      <tr key={idx}>
                        <td><code className="mono">{a.original_field_name}</code><small>→ {a.normalized_field_name}</small></td>
                        <td><Badge className={a.is_duplicate ? 'status-warning' : 'status-pending'}>{a.semantic_type}</Badge>{a.is_duplicate && <small>duplicate</small>}</td>
                        <td style={{ maxWidth: '220px', overflow: 'hidden', textOverflow: 'ellipsis' }}>{a.original_value}</td>
                        <td className="mono" style={{ maxWidth: '220px', overflow: 'hidden', textOverflow: 'ellipsis' }}>{a.normalized_value}</td>
                        <td><small>{a.extraction_method}</small></td>
                        <td className="numeric">{Math.round(a.confidence * 100)}%</td>
                        <td><button type="button" className="pivot-btn" onClick={() => copyText(`a-${idx}`, a.normalized_value)}><Copy size={10}/> {copiedKey === `a-${idx}` ? 'OK' : 'Copy'}</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {record && totalPages > 1 && (
                <div className="row-actions" style={{ marginTop: '10px', justifyContent: 'flex-end' }}>
                  <Button size="sm" variant="secondary" disabled={attrPage === 0} onClick={() => setAttrPage((p) => p - 1)}>Prev</Button>
                  <small className="muted">Page {attrPage + 1} / {totalPages}</small>
                  <Button size="sm" variant="secondary" disabled={attrPage + 1 >= totalPages} onClick={() => setAttrPage((p) => p + 1)}>Next</Button>
                </div>
              )}
            </Card>
          )}

          {section === 'original' && (
            <Card className="evidence-card">
              <div className="card-heading">
                <div><h2><FileCode2 size={15}/> Immutable Original Content</h2><p>Original payload preserved verbatim alongside SHA-256 integrity hash.</p></div>
                <button type="button" className="pivot-btn" onClick={() => copyText('raw', record?.raw_content || rawContent)}><Copy size={11}/> {copiedKey === 'raw' ? 'Copied' : 'Copy raw'}</button>
              </div>
              {record && <div className="evidence-hash-line" style={{ marginBottom: '8px' }}>SHA-256: <code>{record.raw_hash}</code></div>}
              <pre className="task-prompt-pre">{record?.raw_content || rawContent}</pre>
            </Card>
          )}

          {section === 'decoded' && (
            <Card className="evidence-card">
              <div className="card-heading"><div><h2>Side-by-Side Original vs. Decoded Comparison</h2><p>Multiple candidate interpretations shown cleanly without ever overwriting original content.</p></div><Badge>{candidates.length} candidates</Badge></div>
              {candidates.length ? candidates.map((c: any, idx: number) => (
                <div key={idx} className="intel-panel-card">
                  <div className="card-heading" style={{ marginBottom: '4px' }}>
                    <div className="row-actions">
                      <b>{(c.transformation_chain || [c.transformation]).join(' → ')}</b>
                      <Badge className={c.validation_status === 'verified_reversible' ? 'status-completed' : 'status-warning'}>{c.validation_status}</Badge>
                      <Badge>{Math.round(c.confidence * 100)}%</Badge>
                      <Badge className="status-muted">Depth {c.layer_depth || 1}</Badge>
                    </div>
                    <button type="button" className="pivot-btn" onClick={() => copyText(`dec-${idx}`, c.candidate_decoded_text)}><Copy size={10}/> Copy decoded</button>
                  </div>
                  <p>{c.explanation}</p>
                  <div className="intel-compare-grid">
                    <div><span>ORIGINAL FRAGMENT</span><pre className="task-prompt-pre">{c.original_text}</pre></div>
                    <div><span>CANDIDATE DECODED</span><pre className="task-prompt-pre">{c.candidate_decoded_text}</pre></div>
                  </div>
                </div>
              )) : <EmptyState icon={<Binary size={20}/>} title="No encodings or obfuscation detected" description="No Base64, Base32, hex, URL/HTML/Unicode escape, ROT13/Caesar, or compressed streams were triggered."/>}
            </Card>
          )}

          {section === 'encoding' && (
            <Card className="evidence-card">
              <div className="card-heading"><div><h2>Statistical Text &amp; Entropy Analysis</h2><p>Shannon entropy, character distribution, repeated sequences, and structural signatures.</p></div><Badge>Entropy: {stats.entropy ?? 0}</Badge></div>
              <div className="breach-kv-grid">
                <div><span>Length</span><b>{stats.length ?? 0} chars</b></div>
                <div><span>Printable Ratio</span><b>{Math.round((stats.printable_ratio ?? 1) * 100)}%</b></div>
                <div><span>Alpha / Digit / Punct</span><b>{stats.distribution?.alpha_pct ?? 0}% / {stats.distribution?.digit_pct ?? 0}% / {stats.distribution?.punct_pct ?? 0}%</b></div>
                <div><span>Signatures</span><b>{(stats.signatures || []).join(', ') || 'None'}</b></div>
              </div>
              <div className="ai-subgrid" style={{ marginTop: '12px' }}>
                <div className="ai-subpanel"><b>Top Characters</b><div className="pivot-chips">{(stats.top_chars || []).map((t: any, i: number) => <Badge key={i}>{JSON.stringify(t.char)}: {t.count}</Badge>)}</div></div>
                <div className="ai-subpanel"><b>Top Words</b><div className="pivot-chips">{(stats.top_words || []).map((t: any, i: number) => <Badge key={i}>{t.word}: {t.count}</Badge>)}</div></div>
                <div className="ai-subpanel"><b>Repeated Sequences</b><div className="pivot-chips">{(stats.repeated_sequences || []).map((t: any, i: number) => <Badge key={i}>{t.sequence} ×{t.count}</Badge>)}</div></div>
              </div>
            </Card>
          )}

          {section === 'urls' && (
            <Card className="evidence-card">
              <div className="card-heading"><div><h2><Globe2 size={15}/> Extracted &amp; Refanged URLs ({urls.length})</h2><p>Extracted references are treated as untrusted input; never auto-executed. Private hosts are blocked.</p></div></div>
              {urls.length ? (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>NORMALIZED URL</th><th>DOMAIN / PLATFORM ID</th><th>FLAGS</th><th>ORIGIN</th><th>LINK</th></tr></thead>
                    <tbody>
                      {urls.map((u: any, idx: number) => (
                        <tr key={idx}>
                          <td className="mono" style={{ maxWidth: '320px', overflow: 'hidden', textOverflow: 'ellipsis' }}>{u.normalized_url}<small>Raw: {u.raw_reference}</small></td>
                          <td><b>{u.hostname}</b><small>{u.platform}: {u.platform_identifier}</small></td>
                          <td><div className="row-actions">{u.is_defanged && <Badge className="status-warning">Refanged</Badge>}<Badge className={u.safe_public_host ? 'status-completed' : 'status-failed'}>{u.safe_public_host ? 'Public' : 'Blocked/Private'}</Badge></div></td>
                          <td><small>{u.extraction_kind} ({u.origin})</small></td>
                          <td>{u.safe_public_host ? <a className="mini-link" href={u.normalized_url} target="_blank" rel="noreferrer">Open <ExternalLink size={10}/></a> : 'Blocked'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <div className="empty-inline">No URLs or domain references extracted from this record.</div>}
            </Card>
          )}

          {section === 'relationships' && (
            <Card className="evidence-card">
              <div className="card-heading"><div><h2><Network size={15}/> Entity Relationships ({recRels?.items?.length || 0})</h2><p>Confidence-tiered relationships preserving role distinctions and evidence citations.</p></div></div>
              {recRels?.items?.length ? (
                <div className="rel-list">{recRels.items.map((r: any) => (
                  <div key={r.id} className="rel-row">
                    <div className="rel-chain">
                      <code className="rel-node">{r.source}</code>
                      <span className="rel-type">{r.type.replace(/_/g, ' ')}</span>
                      <code className="rel-node">{r.target}</code>
                      <Badge>{Math.round(r.confidence * 100)}%</Badge>
                      <Badge className="status-muted">{r.verification_status}</Badge>
                    </div>
                    <small className="rel-exp">{r.explanation}</small>
                  </div>
                ))}</div>
              ) : <div className="empty-inline">Ingest and correlate a record to materialize graph relationships.</div>}
            </Card>
          )}

          {section === 'timeline' && (
            <Card className="evidence-card">
              <div className="card-heading"><div><h2><Clock size={15}/> Historical Intelligence &amp; Diff Timeline</h2><p>Tracks version-to-version attribute changes while keeping ARGUS collection time separate from source timestamps.</p></div></div>
              {histDiff.has_previous && (
                <div className="ai-subgrid" style={{ marginBottom: '12px' }}>
                  <div className="ai-subpanel"><b>Added Fields ({histDiff.added_fields?.length || 0})</b>{(histDiff.added_fields || []).map((f: any, i: number) => <small key={i}><code>{f.field}</code>: {f.new_value}</small>)}</div>
                  <div className="ai-subpanel"><b>Changed Attributes ({histDiff.changed_attributes?.length || 0})</b>{(histDiff.changed_attributes || []).map((f: any, i: number) => <small key={i}><code>{f.field}</code>: {f.previous_value} → {f.new_value}</small>)}</div>
                  <div className="ai-subpanel"><b>Removed Fields ({histDiff.removed_fields?.length || 0})</b>{(histDiff.removed_fields || []).map((f: any, i: number) => <small key={i}><code>{f.field}</code>: {f.previous_value}</small>)}</div>
                </div>
              )}
              {(histDiff.timestamp_inconsistencies?.length ?? 0) > 0 && (
                <div className="disambig-box" style={{ marginBottom: '12px' }}>
                  <b>Timestamp Inconsistencies</b>
                  {(histDiff.timestamp_inconsistencies || []).map((t: string, i: number) => <small key={i}>{t}</small>)}
                </div>
              )}
              <div className="run-list">
                {(recTimeline?.versions || []).map((v: any) => (
                  <div key={v.id} className="run-item">
                    <div className="run-main">
                      <b><GitCompare size={11}/> Record #{v.id} · Version {v.version} ({v.title})</b>
                      <small>Collected: {v.collection_timestamp ? new Date(v.collection_timestamp).toLocaleString() : '—'} | Source TS: {v.source_timestamp ? new Date(v.source_timestamp).toLocaleString() : 'n/a'}</small>
                    </div>
                    <Badge>E{v.evidence_id}</Badge>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {section === 'evidence' && (
            <Card className="evidence-card">
              <div className="card-heading"><div><h2><ShieldCheck size={15}/> Immutable Evidence Ledger</h2><p>Separates source reliability from extraction confidence; raw content is never mutated.</p></div></div>
              {recEvidence?.evidence ? (
                <div className="evidence-json-wrap">
                  <div className="evidence-hash-line">
                    Evidence ID: <code>E{recEvidence.evidence.id}</code> · SHA-256: <code>{recEvidence.raw_hash}</code> · Verification: <code>{recEvidence.evidence.verification_status}</code>
                  </div>
                  <div className="breach-kv-grid">
                    <div><span>Source Name</span><b>{recEvidence.evidence.source_name}</b></div>
                    <div><span>Source Reliability</span><b>{Math.round(recEvidence.source_reliability * 100)}%</b></div>
                    <div><span>Extraction Confidence</span><b>{Math.round(recEvidence.extraction_confidence * 100)}%</b></div>
                    <div><span>Attribute Provenance Links</span><b>{recEvidence.attribute_provenance_count}</b></div>
                  </div>
                  <pre>{JSON.stringify(recEvidence.evidence.data, null, 2)}</pre>
                </div>
              ) : <div className="empty-inline">Select an ingested record to view immutable ledger provenance.</div>}
            </Card>
          )}

          {!embedded && section === 'ai' && (
            <Card className="evidence-card">
              <div className="card-heading">
                <div><h2><FileText size={15}/> Evidence-Cited AI Analysis</h2><p>AI conclusions cite Evidence IDs and are never presented as direct source observations.</p></div>
                {record && <Button size="sm" onClick={() => runAiSummary.mutate()} disabled={runAiSummary.isPending}><Sparkles size={12}/> {runAiSummary.isPending ? 'Analyzing...' : 'Generate AI analysis'}</Button>}
              </div>
              {runAiSummary.error && <div className="error-message">{(runAiSummary.error as Error).message}</div>}
              {aiNoteReply ? (
                <div className="inline-ai-reply">
                  <div className="answer-heading"><span>AI ANALYST OUTPUT (NOT SOURCE EVIDENCE)</span><small>{aiNoteReply.provider}</small></div>
                  <pre>{aiNoteReply.answer}</pre>
                </div>
              ) : <div className="empty-inline">Click <b>Generate AI analysis</b> (or use <b>AI Mode &amp; Agents</b> for Full AI task-specific prompts).</div>}
            </Card>
          )}
        </>
      )}
    </div>
  )
}
