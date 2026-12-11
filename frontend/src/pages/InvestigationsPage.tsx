import { usesEmbeddedAndroidBackend } from '../lib/platform'
import { canRunExistingInvestigation } from '../lib/runtimeCapabilities'
import { startEmbeddedJob, publicSourceDescription, useEmbeddedWorker } from '../lib/embeddedJobs'
import { useConnectivity } from '../lib/connectivity'
import { ChangeEvent, FormEvent, useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Camera, Copy, Download, Eye, EyeOff, Filter, FolderKanban, Image as ImageIcon, Plus, Radar, Search, Sparkles, Trash2, Upload, X } from 'lucide-react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { api, AIInteractionMode, downloadInvestigationBundle, Investigation, InvestigationMode, TargetType, UploadedImage, uploadInvestigationImage } from '../lib/api'
import { copyTextCrossPlatform, isCapacitorNative, pickImageCrossPlatform } from '../lib/platform'
import { AuthenticatedImage } from '../components/AuthenticatedImage'
import { buildFullAISetupPrompt } from '../lib/aiOnboardingPrompt'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { EmptyState } from '../components/EmptyState'

const statusClass: Record<string, string> = {
  running: 'status-running', pending: 'status-pending', queued: 'status-pending', recovering: 'status-warning', paused: 'status-warning',
  completed: 'status-completed', partially_completed: 'status-warning', failed: 'status-failed', cancelled: 'status-muted',
}

type Candidate = { target_type: TargetType; normalized: string; confidence: number; reason: string }
type DetectedTarget = { target_type: TargetType; normalized: string; ambiguous?: boolean; interpretation?: string; candidates?: Candidate[] }

export function InvestigationsPage() {
  const canRunInvestigation = canRunExistingInvestigation()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const draft = useLocation().state as { prefillType?: TargetType; prefillTarget?: string; reviewType?: boolean } | null
  const prefillType = draft?.prefillType || (params.get('targetType') as TargetType) || 'domain'
  const prefillTarget = draft?.prefillTarget || params.get('target') || ''
  const prefillTitle = params.get('title') || ''
  const [creating, setCreating] = useState(params.get('new') === '1')
  const [omniInput, setOmniInput] = useState('')
  const [omniError, setOmniError] = useState('')
  const [omniDetected, setOmniDetected] = useState<DetectedTarget | null>(null)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [showHidden, setShowHidden] = useState(false)
  const [showCollections, setShowCollections] = useState(false)
  const [collectionName, setCollectionName] = useState('')
  const [selectedInvIds, setSelectedInvIds] = useState<number[]>([])
  const [activeCollectionId, setActiveCollectionId] = useState<number | null>(null)
  const [portabilityMsg, setPortabilityMsg] = useState('')
  const [portabilityError, setPortabilityError] = useState('')
  const [exportingAll, setExportingAll] = useState(false)
  const [copiedRowKey, setCopiedRowKey] = useState('')

  const queryClient = useQueryClient()
  const { data, isLoading } = useQuery({
    queryKey: ['investigations', showHidden],
    queryFn: () => api<{items: Investigation[]; total: number; hidden_count?: number}>(`/api/v1/investigations?include_hidden=${showHidden}`),
    refetchInterval: 10000,
  })
  const { data: collections } = useQuery({ queryKey: ['collections'], queryFn: () => api<{items: any[]}>('/api/v1/collections'), enabled: showCollections })
  const { data: comparison } = useQuery({ queryKey: ['collection-compare', activeCollectionId], queryFn: () => api<any>(`/api/v1/collections/${activeCollectionId}/compare`), enabled: !!activeCollectionId })

  useEffect(() => {
    if (params.get('new') === '1') setCreating(true)
  }, [params])

  const closeModal = () => {
    setCreating(false)
    if (params.has('new')) setParams({}, { replace: true, state: null })
  }

  const create = useMutation({
    mutationFn: async (body: any) => {
      const { _autoRun, _localRun, _publicSources, ...payload } = body
      const created = await api<Investigation>('/api/v1/investigations', { method: 'POST', body: JSON.stringify(payload) })
      let autoStartError = ''
      if (_autoRun && canRunInvestigation) {
        try {
          await api(`/api/v1/investigations/${created.id}/run`, { method: 'POST', body: JSON.stringify({ mode: payload.mode || 'standard' }) })
        } catch (error) {
          autoStartError = error instanceof Error ? error.message : 'The investigation could not start.'
        }
      }
      if (_localRun && usesEmbeddedAndroidBackend()) {
        try {
          await startEmbeddedJob(created.id, _publicSources === true)
        } catch (error) {
          autoStartError = error instanceof Error ? error.message : 'The local investigation could not start.'
        }
      }
      return { created, localRun: !!_localRun, autoStartError }
    },
    onSuccess: ({ created, localRun, autoStartError }) => {
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      closeModal()
      if (created.ai_mode === 'ai_only') {
        const prompt = buildFullAISetupPrompt({ investigationId: created.id, target: created.target, targetType: created.target_type })
        navigator.clipboard?.writeText(prompt)
      }
      const tab = localRun ? '?localRun=1' : created.ai_mode === 'ai_only' ? '?tab=ai_mode&copied=1' : ''
      navigate(`/investigations/${created.id}${tab}`, { state: autoStartError ? { autoStartError } : null })
    },
  })

  const createCollection = useMutation({
    mutationFn: () => api('/api/v1/collections', { method: 'POST', body: JSON.stringify({ name: collectionName, investigation_ids: selectedInvIds }) }),
    onSuccess: (res: any) => {
      setCollectionName('')
      setSelectedInvIds([])
      setActiveCollectionId(res.id)
      queryClient.invalidateQueries({ queryKey: ['collections'] })
    },
  })

  const toggleHide = useMutation({
    mutationFn: ({ id, hide, exclude }: { id: number; hide: boolean; exclude: boolean }) =>
      api(`/api/v1/investigations/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_hidden: hide, exclude_from_correlation: exclude }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })

  const copyInv = useMutation({
    mutationFn: (id: number) => api<{id: number}>(`/api/v1/investigations/${id}/duplicate`, { method: 'POST' }),
    onSuccess: ({ id }) => {
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      navigate(`/investigations/${id}`)
    },
  })

  const deleteInv = useMutation({
    mutationFn: (id: number) => api(`/api/v1/investigations/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })

  const importBundle = useMutation({
    mutationFn: async (file: File) => {
      if (file.size > 50 * 1024 * 1024) throw new Error('Import is larger than the 50 MiB limit')
      const raw = await file.text()
      const parsed = JSON.parse(raw)
      return api<{ imported_count: number; investigations: { id: number; title: string }[] }>(
        '/api/v1/investigations/import',
        { method: 'POST', body: JSON.stringify(parsed) },
      )
    },
    onSuccess: (res) => {
      setPortabilityError('')
      setPortabilityMsg(`Imported ${res.imported_count} investigation(s): ${res.investigations.map((i) => `#${i.id} ${i.title}`).join(', ')}`)
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err: Error) => {
      setPortabilityMsg('')
      setPortabilityError(err.message || 'Failed to import investigation JSON bundle')
    },
  })

  const exportAllInvestigations = async () => {
    setExportingAll(true)
    setPortabilityError('')
    try {
      await downloadInvestigationBundle()
      setPortabilityMsg('Exported all investigations with integrity metadata and available image attachments.')
    } catch (err: any) {
      setPortabilityError(err.message || 'Export failed')
    } finally {
      setExportingAll(false)
    }
  }

  const launchTarget = (targetType: TargetType, normalized: string) => {
    navigate('/investigations?new=1', { state: { prefillType: targetType, prefillTarget: normalized } })
  }

  const quickLaunch = async (event: FormEvent) => {
    event.preventDefault()
    const q = omniInput.trim()
    if (!q) return
    setOmniError('')
    setOmniDetected(null)
    try {
      const detected = await api<DetectedTarget>(`/api/v1/targets/detect?q=${encodeURIComponent(q)}`)
      if (detected.ambiguous && (detected.candidates?.length || 0) > 1) {
        setOmniDetected(detected)
        return
      }
      launchTarget(detected.target_type, detected.normalized)
    } catch (err: any) {
      setOmniError(err.message || 'Could not detect indicator type')
    }
  }

  const items = (data?.items || []).filter((item) => (filter === 'all' || item.status === filter) && `${item.title} ${item.target} ${item.target_type} ${item.mode || ''}`.toLowerCase().includes(search.toLowerCase()))

  return <div className="page-stack">
    <div className="page-heading">
      <div><div className="eyebrow">INTELLIGENCE WORKSPACES</div><h1>Investigations</h1><p>Universal indicator detection, adaptive multi-hop collection, and cross-investigation collections.</p></div>
      <div className="workspace-actions">
        <Button variant="secondary" onClick={exportAllInvestigations} disabled={exportingAll || !(data?.items?.length)}>
          <Download size={15}/> {exportingAll ? 'Exporting...' : 'Export all'}
        </Button>
        <label className="btn btn-secondary" style={{ cursor: 'pointer' }}>
          <Upload size={15}/> {importBundle.isPending ? 'Importing...' : 'Import'}
          <input
            type="file"
            accept=".json,application/json"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) importBundle.mutate(f)
              e.target.value = ''
            }}
          />
        </label>
        <Button variant="secondary" onClick={() => setShowCollections(!showCollections)}><FolderKanban size={15}/> {showCollections ? 'Hide collections' : 'Collections & compare'}</Button>
        <Button onClick={() => setCreating(true)}><Plus size={16}/> New investigation</Button>
      </div>
    </div>

    {portabilityMsg && <div className="description-banner">{portabilityMsg}</div>}
    {copyInv.error && <div role="alert" className="error-message">{copyInv.error.message}</div>}
    {toggleHide.error && <div role="alert" className="error-message">{toggleHide.error.message}</div>}
    {portabilityError && <div className="error-message">{portabilityError}</div>}

    <Card className="omni-card">
      <form className="omni-form" onSubmit={quickLaunch}>
        <Sparkles size={16}/>
        <Input value={omniInput} onChange={(e) => { setOmniInput(e.target.value); setOmniDetected(null) }} placeholder="Paste any indicator: domain, IP, URL, AS13335, SHA-256 hash/cert, Organization, Name, @username, email, +phone, crypto, or image URL..."/>
        <Button type="submit" disabled={create.isPending || omniInput.trim().length < 2}>
          <Radar size={15}/> Review target
        </Button>
      </form>
      {omniDetected && (
        <div className="disambig-box">
          <div><b>Interpreted as: {omniDetected.interpretation}</b><small>Multiple indicator types are plausible — select one to launch:</small></div>
          <div className="pivot-chips">
            {(omniDetected.candidates || []).map((c, idx) => (
              <button key={idx} className="pivot-btn" onClick={() => launchTarget(c.target_type, c.normalized)}>
                [{c.target_type}] {c.normalized} ({Math.round(c.confidence * 100)}%) — {c.reason}
              </button>
            ))}
          </div>
        </div>
      )}
      {omniError && <div className="error-message">{omniError}</div>}
    </Card>

    {showCollections && (
      <Card className="evidence-card">
        <div className="card-heading"><div><h2>Investigation collections & comparison</h2><p>Group multiple investigations to identify shared entities, infrastructure, and overlapping assets.</p></div><Badge>{collections?.items?.length || 0} collections</Badge></div>
        <div className="form-two">
          <div className="modal-form">
            <label>Collection name<Input value={collectionName} onChange={(e) => setCollectionName(e.target.value)} placeholder="e.g. Q4 Vendor Perimeter"/></label>
            <div className="collection-pick-list">
              {(data?.items || []).slice(0, 12).map((inv) => (
                <label key={inv.id} className="consent-line">
                  <input type="checkbox" checked={selectedInvIds.includes(inv.id)} onChange={(e) => setSelectedInvIds(e.target.checked ? [...selectedInvIds, inv.id] : selectedInvIds.filter((x) => x !== inv.id))}/>
                  <span>{inv.title} (<code>{inv.target}</code>)</span>
                </label>
              ))}
            </div>
            <Button size="sm" disabled={!collectionName.trim() || selectedInvIds.length < 2 || createCollection.isPending} onClick={() => createCollection.mutate()}>
              Compare {selectedInvIds.length} investigations
            </Button>
          </div>
          <div>
            {(collections?.items || []).map((c: any) => (
              <div key={c.id} className="run-item">
                <div><b>{c.name}</b><small>{c.investigation_ids.length} investigations</small></div>
                <Button size="sm" variant="secondary" onClick={() => setActiveCollectionId(c.id)}>Compare</Button>
              </div>
            ))}
            {comparison && (
              <div className="comparison-panel">
                <b>Shared indicators across “{comparison.collection.name}” ({comparison.shared_indicators.length})</b>
                {comparison.shared_indicators.length ? comparison.shared_indicators.map((s: any, idx: number) => (
                  <div key={idx} className="corr-item">
                    <code>[{s.entity_type}] {s.value}</code>
                    <small>Appears in {s.investigation_count} investigations: {s.investigations.map((i: any) => i.title).join(', ')}</small>
                  </div>
                )) : <small className="muted">No shared entities discovered across the selected investigations yet.</small>}
              </div>
            )}
          </div>
        </div>
      </Card>
    )}

    <Card className="list-card">
      <div className="list-toolbar">
        <div className="search-input"><Search size={16}/><Input placeholder="Search by title, target, or mode..." value={search} onChange={(e) => setSearch(e.target.value)}/></div>
        <div className="filter-control"><Filter size={15}/><select value={filter} onChange={(e) => setFilter(e.target.value)}><option value="all">All statuses</option><option value="running">Running</option><option value="pending">Pending</option><option value="paused">Paused</option><option value="completed">Completed</option><option value="partially_completed">Partially completed</option><option value="failed">Failed</option><option value="cancelled">Cancelled</option></select></div>
        <button
          type="button"
          className={`pivot-btn ${showHidden ? 'active' : ''}`}
          onClick={() => setShowHidden((v) => !v)}
          title="Include archived investigations"
        >
          {showHidden ? <Eye size={13}/> : <EyeOff size={13}/>} {showHidden ? 'Showing archived' : `Archive (${data?.hidden_count ?? 0})`}
        </button>
        <span className="list-count">{items.length} investigations</span>
      </div>
      {isLoading ? <div className="loading-state">Loading investigations...</div> : items.length ? (
        <div className="investigation-list">
          {items.map((item) => (
            <div className="investigation-item" key={item.id}>
              <Link className="investigation-link-main" to={`/investigations/${item.id}`}>
                <div className="investigation-symbol"><Radar size={18}/></div>
                <div className="investigation-main">
                  <b><code className="mono">#{item.id}</code> {item.title}</b>
                  <span>{item.target_type.toUpperCase()} <i>·</i> <code className="investigation-target">{item.target}</code> <i>·</i> {item.mode || 'standard'}</span>
                  <small>{item.description || 'No description provided'}</small>
                </div>
                <div className="investigation-metrics"><span><b>{item.entities_count}</b><small>ENTITIES</small></span><span><b>{item.evidence_count}</b><small>EVIDENCE</small></span></div>
                {(item.is_hidden || item.exclude_from_correlation) && <Badge className="status-muted">{item.is_hidden ? 'Archived' : 'Excluded from cross-case matches'}</Badge>}
                <Badge className={statusClass[item.status] || ''}><i className="badge-dot"/>{usesEmbeddedAndroidBackend() && item.status === 'pending' ? 'Created' : item.status.replace(/_/g, ' ')}</Badge>
                <div className="investigation-updated">{item.updated_at ? new Date(item.updated_at).toLocaleDateString() : '—'}</div>
                <ArrowRight className="item-arrow" size={16}/>
              </Link>
              <div className="row-action-btns">
                <button type="button" className="pivot-btn" disabled={copyInv.isPending || ['running', 'queued', 'recovering'].includes(item.status)}
                  onClick={() => copyInv.mutate(item.id)}><Copy size={12}/> Duplicate</button>
                <button
                  type="button"
                  className="pivot-btn"
                  title={`Copy Investigation ID #${item.id}`}
                  onClick={() => {
                    navigator.clipboard?.writeText(String(item.id))
                    setCopiedRowKey(`id-${item.id}`)
                    setTimeout(() => setCopiedRowKey(''), 1500)
                  }}
                >
                  <Copy size={12}/> {copiedRowKey === `id-${item.id}` ? `Copied #${item.id}!` : `#${item.id}`}
                </button>
                <button
                  type="button"
                  className="pivot-btn"
                  title={`Copy Full AI Setup Prompt pre-filled with Investigation ID #${item.id}`}
                  onClick={() => {
                    navigator.clipboard?.writeText(buildFullAISetupPrompt({ investigationId: item.id, target: item.target, targetType: item.target_type }))
                    setCopiedRowKey(`p-${item.id}`)
                    setTimeout(() => setCopiedRowKey(''), 1600)
                  }}
                >
                  <Sparkles size={12}/> {copiedRowKey === `p-${item.id}` ? `Copied Prompt #${item.id}!` : `AI Prompt #${item.id}`}
                </button>
                <button
                  type="button"
                  className="pivot-btn"
                  disabled={toggleHide.isPending}
                  title={item.is_hidden ? 'Restore investigation' : 'Archive investigation'}
                  onClick={() => toggleHide.mutate({ id: item.id, hide: !item.is_hidden, exclude: Boolean(item.exclude_from_correlation) })}
                >
                  {item.is_hidden ? <Eye size={12}/> : <EyeOff size={12}/>} {item.is_hidden ? 'Restore' : 'Archive'}
                </button>
                <button
                  type="button"
                  className="pivot-btn btn-danger-outline"
                  disabled={deleteInv.isPending}
                  title="Permanently delete this investigation"
                  onClick={() => { if (window.confirm(`Delete investigation "${item.title}"? This removes all its entities, evidence, and reports.`)) deleteInv.mutate(item.id) }}
                >
                  <Trash2 size={12}/> Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : <EmptyState icon={<Radar size={22}/>} title="Nothing here yet" description="Try another filter or launch your first investigation." action={<Button size="sm" onClick={() => setCreating(true)}><Plus size={14}/> New investigation</Button>}/>}
    </Card>

    {creating && <CreateModal reviewType={draft?.reviewType} initialType={prefillType} initialTarget={prefillTarget} initialTitle={prefillTitle} onClose={closeModal} onSubmit={(body) => create.mutate(body)} loading={create.isPending} error={create.error?.message}/>}
  </div>
}

const TARGET_PLACEHOLDERS: Record<TargetType, string> = {
  domain: 'example.com',
  ip: '1.1.1.1',
  url: 'https://example.com/about',
  email: 'analyst@example.com',
  username: 'octocat',
  name: 'Linus Torvalds',
  organization: 'Cloudflare, Inc.',
  phone: '+14155552671',
  crypto: 'bc1q... or 0x...',
  hash: 'SHA-256 / SHA-1 / MD5 hex',
  cert: '64-hex SHA-256 fingerprint',
  asn: 'AS13335',
  image: 'https://example.com/photo.jpg (or upload below)',
  gaia: 'Bare 18–22 digit GAIA-shaped ID (numeric format is not verification)',
}

const SCOPE_DESCRIPTIONS: Record<TargetType, string> = {
  domain: 'Passive DNS, RDAP, certificate transparency, TLS inspection, web metadata, threat intel, and social/image link extraction.',
  ip: 'IP RDAP, reverse DNS, geolocation/ASN, Shodan InternetDB, OTX/Tor/Feodo threat intel, and common port checks.',
  url: 'Safe pinned-IP HTTP inspection for headers, page title, emails, and OpenGraph images.',
  email: 'MX/SPF/DMARC, public breach exposure feeds, signed-up platforms, social search, and app correlation.',
  username: 'Public platform enumeration, social search, commit leaks, possible names, and avatars.',
  name: 'Public GitHub/Wikipedia/web identity search and candidate username permutation.',
  organization: 'GitHub organization search, public domains, contact emails, and Wikipedia summary.',
  phone: 'International carrier, region, line type, timezones, and public web mention discovery.',
  crypto: 'Bitcoin, Ethereum, Litecoin, Dogecoin, or Solana balance, tokens, and counterparty tracing.',
  hash: 'Cryptographic hash classification and authorized MalwareBazaar / ThreatFox lookup.',
  cert: 'Certificate Transparency log lookup by SHA-256 certificate fingerprint.',
  asn: 'RIPEstat AS holder, announced BGP prefixes, and authoritative abuse contacts.',
  image: 'EXIF camera/software tags, GPS coordinates, MD5/SHA-256/dHash, and reverse-image pivots.',
  gaia: 'Validates a supplied numeric identifier and reports field-by-field availability. A GAIA number alone cannot retrieve private profile, Chat, Play Games, or calendar data; Google numeric ID namespaces are not interchangeable.',
}

const CASE_TEMPLATES: { name: string; type: TargetType; scope: string }[] = [
  { name: 'Public infrastructure research', type: 'asn', scope: 'Review public registration and routing. Record observation dates and distinguish shared infrastructure from ownership.' },
  { name: 'Domain analysis', type: 'domain', scope: 'Review public DNS, registration and certificate records. Record which source supports each observation.' },
  { name: 'Organization research', type: 'organization', scope: 'Use exact registry references and published websites. Keep similarly named organizations separate.' },
  { name: 'Application verification', type: 'organization', scope: 'Record the official store page, publisher, and exact listing or package identifier. Corroborate publisher claims with official links.' },
  { name: 'Media analysis', type: 'image', scope: 'Inspect the authorized file, record its hash and available metadata, and keep observations separate from interpretations.' },
  { name: 'Authorized security assessment', type: 'domain', scope: 'Record the owner, written authorization, approved targets and dates. Review published advisories and passive observations within that scope.' },
]

function CreateModal({
  initialType = 'domain',
  initialTarget = '',
  initialTitle = '',
  reviewType = false,
  onClose,
  onSubmit,
  loading,
  error,
}: {
  initialType?: TargetType; initialTarget?: string; initialTitle?: string; reviewType?: boolean;
  onClose: () => void; onSubmit: (body: any) => void; loading: boolean; error?: string
}) {
  const canRunInvestigation = canRunExistingInvestigation()
  const [title, setTitle] = useState(initialTitle)
  const [description, setDescription] = useState('')
  const [targetType, setTargetType] = useState<TargetType>(initialType)
  const [target, setTarget] = useState(initialTarget)
  const [mode, setMode] = useState<InvestigationMode>(canRunInvestigation ? 'standard' : 'manual')
  const [aiMode, setAiMode] = useState<AIInteractionMode>(canRunInvestigation ? 'hybrid' : 'manual')
  const [maxHops, setMaxHops] = useState(2)
  const [secondaryRaw, setSecondaryRaw] = useState('')
  const [authorized, setAuthorized] = useState(false)
  const [secondaryError, setSecondaryError] = useState('')
  const [autoRun, setAutoRun] = useState(canRunInvestigation)
  const worker = useEmbeddedWorker()
  const network = useConnectivity((s) => s.networkStatus)
  const localReady = usesEmbeddedAndroidBackend() && worker.data?.worker === 'ready' && worker.data?.database === 'ready'
  const sourceNotice = worker.data?.public_targets.includes(targetType) ? publicSourceDescription(targetType, target) : ''
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [uploaded, setUploaded] = useState<UploadedImage | null>(null)
  const [copiedSetup, setCopiedSetup] = useState(false)
  const [showSetupPrompt, setShowSetupPrompt] = useState(false)

  const setupPromptText = buildFullAISetupPrompt({ target, targetType })
  const copySetupPrompt = () => {
    void copyTextCrossPlatform(setupPromptText)
    setCopiedSetup(true)
    setTimeout(() => setCopiedSetup(false), 1600)
  }

  const uploadSelectedFile = async (file: File) => {
    setUploading(true)
    setUploadError('')
    try {
      const info = await uploadInvestigationImage(file)
      setUploaded(info)
      setTarget(info.target)
      if (!title) setTitle(`Image OSINT: ${info.original_name}`)
    } catch (err: any) {
      setUploadError(err.message || 'Image upload failed')
    } finally {
      setUploading(false)
    }
  }

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return
    await uploadSelectedFile(file)
  }

  const handleNativeImage = async (source: 'camera' | 'photos') => {
    setUploadError('')
    try {
      const file = await pickImageCrossPlatform(source)
      if (file) await uploadSelectedFile(file)
    } catch (err: any) {
      setUploadError(err?.message || 'Unable to capture or select image')
    }
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSecondaryError('')
    const action = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value
    const secondary_targets: { target_type: TargetType; target: string }[] = []
    const lines = secondaryRaw.split(/\r?\n/).map((s) => s.trim()).filter(Boolean)
    if (lines.length > 10) {
      setSecondaryError('Enter up to 10 additional targets.')
      return
    }
    for (const line of lines) {
      try {
        const det = await api<DetectedTarget>(`/api/v1/targets/detect?q=${encodeURIComponent(line)}`)
        if (det.ambiguous) throw new Error('Ambiguous secondary target')
        secondary_targets.push({ target_type: det.target_type, target: det.normalized })
      } catch {
        setSecondaryError(`Could not determine the type for “${line}”. Add it after saving the case, where you can select its type.`)
        return
      }
    }
    onSubmit({
      title, description, target_type: targetType, target, mode, ai_mode: aiMode, max_hops: maxHops,
      secondary_targets, authorization_confirmed: authorized, _autoRun: canRunInvestigation && autoRun,
      _localRun: action === 'public' || action === 'review',
      _publicSources: action === 'public',
    })
  }

  return <div className="modal-backdrop" onClick={onClose}><div className="modal-card" role="dialog" aria-modal="true" aria-labelledby="create-investigation-title" onClick={(e) => e.stopPropagation()}>
    <div className="modal-heading"><div><h2 id="create-investigation-title">Create investigation</h2><p>Add a target and define what you plan to research.</p></div><button type="button" className="icon-btn" aria-label="Close creation form" onClick={onClose}><X size={18}/></button></div>
    <form className="modal-form" onSubmit={submit}>
      <label>Template <span className="optional">OPTIONAL</span>
        <select className="input" defaultValue="" onChange={event => {
          const template = CASE_TEMPLATES.find(item => item.name === event.target.value)
          if (!template) return
          if (!title) setTitle(template.name)
          if (!description) setDescription(template.scope)
          if (!target) setTargetType(template.type)
          setAutoRun(false)
        }}>
          <option value="">Blank investigation</option>
          {CASE_TEMPLATES.map(item => <option key={item.name}>{item.name}</option>)}
        </select>
      </label>
      {reviewType && <p className="description-banner">Several types match this clue. Review the selected type before creating the case.</p>}
      <label>Investigation title<Input required minLength={2} maxLength={180} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Example: Target footprint & correlations"/></label>
      <div className="form-two">
        <label>Target type
          <select className="input" value={targetType} onChange={(e) => { setTargetType(e.target.value as TargetType); setTarget(''); setUploaded(null); setAuthorized(false) }}>
            <option value="domain">Domain</option>
            <option value="ip">Public IP</option>
            <option value="url">Public URL</option>
            <option value="asn">{canRunInvestigation ? 'ASN (BGP Prefixes)' : 'ASN'}</option>
            <option value="cert">TLS Cert Fingerprint</option>
            <option value="hash">File Hash (MD5/SHA1/SHA256)</option>
            <option value="email">Email</option>
            <option value="gaia">Google numeric ID (GAIA-shaped, unverified)</option>
            <option value="username">Username</option>
            <option value="name">Full Name / Person</option>
            <option value="organization">Organization</option>
            <option value="phone">Phone Number</option>
            <option value="crypto">Crypto Wallet</option>
            <option value="image">{canRunInvestigation ? 'Image (EXIF + GPS + Hashes)' : 'Image (File Properties + SHA-256)'}</option>
          </select>
        </label>
        <label>Target value<Input required value={target} onChange={(e) => { setTarget(e.target.value); setUploaded(null) }} placeholder={targetType === 'image' && !canRunInvestigation ? 'Upload an image below' : targetType === 'organization' && localReady ? 'Registry name, github:owner/repo or appstore:284910350' : TARGET_PLACEHOLDERS[targetType]}/></label>
      </div>
      {targetType === 'domain' && /[/:@#]/.test(target) && (
        <div className="scope-note">
          <span>SMART TARGET HINT</span>
          <p>
            Looks like you entered a URL or path while <b>Domain</b> is selected — ARGUS will automatically unwrap <code>https://example.com/</code> to domain <code>example.com</code> or switch URLs with paths to <b>Public URL</b>.
          </p>
        </div>
      )}
      {canRunInvestigation && <details className="case-advanced"><summary>Advanced settings</summary><div className="form-two">
        <label>Investigation mode
          <select className="input" value={mode} onChange={(e) => setMode(e.target.value as InvestigationMode)}>
            <option value="quick">Quick Scan (Hop 0, fast)</option>
            <option value="standard">Standard Investigation (Balanced)</option>
            <option value="deep">Deep Investigation (Multi-hop pivots)</option>
            <option value="targeted">Targeted Investigation</option>
            <option value="monitoring">Continuous Monitoring (Bypass cache)</option>
            <option value="manual">Manual Investigation (Analyst pivots)</option>
          </select>
        </label>
        <label>ARGUS AI Mode
          <select className="input" value={aiMode} onChange={(e) => { const next = e.target.value as AIInteractionMode; setAiMode(next); if (next === 'ai_only') setShowSetupPrompt(true) }}>
            <option value="hybrid">Hybrid (Human + LLM Endpoint)</option>
            <option value="ai_only">Full AI (Agent Task Prompts · No Endpoint)</option>
            <option value="manual">Manual (Human Analyst Only)</option>
          </select>
        </label>
      </div>
      {aiMode === 'ai_only' && (
        <div className="ai-setup-card">
          <div className="ai-setup-card-head">
            <b>Full AI Mode — Agent Setup Prompt &amp; Anti-Drift Guide</b>
            <div className="row-actions">
              <button type="button" className="pivot-btn" onClick={() => setShowSetupPrompt((v) => !v)}>
                {showSetupPrompt ? 'Hide prompt' : 'View prompt'}
              </button>
              <button type="button" className="pivot-btn active" onClick={copySetupPrompt}>
                {copiedSetup ? 'Copied setup prompt!' : 'Copy Agent Setup Prompt'}
              </button>
            </div>
          </div>
          <small className="muted">
            Clicking <b>Create &amp; run</b> opens this workspace with the <b>exact numeric Investigation ID</b> auto-filled into this prompt for Claude, ChatGPT, Gemini, Antigravity, Cursor, or your CLI/MCP agent.
          </small>
          {showSetupPrompt && <pre className="ai-setup-pre">{setupPromptText}</pre>}
        </div>
      )}
      <label>Max pivot hops (0–4)
        <Input type="number" min={0} max={4} value={maxHops} onChange={(e) => setMaxHops(Number(e.target.value))}/>
      </label></details>}
      {targetType === 'image' && <div className="image-upload-box"><label className="upload-trigger"><Upload size={15}/><span>{uploading ? 'Uploading & verifying image...' : 'Upload local image (JPEG, PNG, WebP, GIF, TIFF)'}</span><input type="file" accept="image/*" onChange={handleFile} hidden/></label>{isCapacitorNative() && <div className="row-actions" style={{marginTop: 8}}><Button type="button" size="sm" variant="secondary" disabled={uploading} onClick={() => void handleNativeImage('camera')}><Camera size={13}/> Camera</Button><Button type="button" size="sm" variant="secondary" disabled={uploading} onClick={() => void handleNativeImage('photos')}><ImageIcon size={13}/> Photo library</Button></div>}{uploaded && <div className="upload-preview"><AuthenticatedImage source={uploaded.target} alt={uploaded.original_name}/><div><b>{uploaded.original_name}</b><small>{uploaded.format} · {uploaded.width}×{uploaded.height} · {(uploaded.size_bytes / 1024).toFixed(1)} KB</small></div></div>}{uploadError && <div className="error-message">{uploadError}</div>}</div>}
      <label>Additional related targets <span className="optional">OPTIONAL (ONE PER LINE)</span><textarea className="input textarea" value={secondaryRaw} onChange={(e) => setSecondaryRaw(e.target.value)} placeholder="Add related domains, IPs, ASNs, or handles to analyze together..." rows={2}/></label>
      <label>Description & scope <span className="optional">OPTIONAL</span><textarea className="input textarea" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Purpose, authorization reference, scope boundaries..." rows={2}/></label>
      {(targetType === 'email' || secondaryRaw.includes('@')) && <label className="consent-line"><input type="checkbox" checked={authorized} onChange={(e) => setAuthorized(e.target.checked)}/><span>I own these email addresses or have permission to include them in this case.</span></label>}
      {canRunInvestigation && <label className="consent-line"><input type="checkbox" checked={autoRun} onChange={(e) => setAutoRun(e.target.checked)}/><span>Start adaptive OSINT collection immediately after creating workspace</span></label>}
      {localReady && sourceNotice && <p className="muted">{sourceNotice} {network === 'offline'
        ? 'Live lookups need internet. You can create this case without them.'
        : 'Create & run live includes all listed public lookups.'}</p>}
      <div className="scope-note"><span>COLLECTION SCOPE</span><p>{canRunInvestigation ? SCOPE_DESCRIPTIONS[targetType]
        : targetType === 'domain' || targetType === 'url'
          ? 'On-device review and optional public sources. The app does not open URLs or scan hosts.'
          : targetType === 'ip' || targetType === 'asn'
            ? 'On-device review and optional RIPEstat routing data. The app does not contact the target.'
            : targetType === 'email' || targetType === 'hash' || targetType === 'crypto'
              ? (sourceNotice || 'This format has no embedded live lookup. You can still review the case offline.')
              : targetType === 'organization'
              ? 'The local engine can look up an exact ROR organization name or an explicit GitHub organization or repository.'
              : targetType === 'image'
            ? 'The local engine reads the properties and SHA-256 of an image you upload. It does not identify a location or source.'
            : 'Review the supplied target and saved evidence on-device. No external lookup runs for this target type.'}</p></div>
      {(secondaryError || error) && <div className="error-message" role="alert">{secondaryError || error}</div>}
      <div className="modal-actions">
        <Button variant="secondary" type="button" onClick={onClose}>Cancel</Button>
        {localReady && sourceNotice && network !== 'offline' && <Button type="submit" value="public"
          disabled={loading || uploading || (targetType === 'email' && !authorized)}>
          {loading ? 'Creating...' : 'Create & run live'}<ArrowRight size={15}/>
        </Button>}
        {localReady && (!sourceNotice || network === 'offline') && <Button type="submit" value="review"
          disabled={loading || uploading || (targetType === 'email' && !authorized)}>
          {loading ? 'Creating...' : 'Create & review offline'}<ArrowRight size={15}/>
        </Button>}
        <Button variant={localReady ? 'secondary' : 'primary'} type="submit" value="create"
          disabled={loading || uploading || (targetType === 'email' && !authorized)}>
          {loading ? 'Creating...' : canRunInvestigation && autoRun ? 'Create & run' : 'Create workspace'}
        </Button>
      </div>
    </form>
  </div></div>
}
