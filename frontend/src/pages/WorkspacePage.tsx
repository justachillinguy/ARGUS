import { useWorkspaceStatusLabel } from '../lib/connectivity'
import { useInvestigationExecutionCapability } from '../lib/runtimeCapabilities'
import { EmbeddedInvestigation } from '../components/EmbeddedInvestigation'
import { FormEvent, Fragment, lazy, Suspense, useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, ArrowLeft, ArrowUp, ArrowUpRight, AtSign, BrainCircuit, Building2, CalendarDays, Check,
  ChevronDown, ChevronRight, Clock, Coins, Compass, Cpu, Download, ExternalLink, Eye, EyeOff, FileText, GitFork, Globe2,
  Image as ImageIcon, KeyRound, Lightbulb, Mail, MapPin, MessageSquarePlus, Network, PauseCircle,
  Phone, Play, Plug, Plus, RefreshCw, RotateCcw, Search, SearchCheck, ShieldAlert, ShieldCheck, Smartphone, Sparkles,
  StopCircle, Target, Trash2, User, X,
} from 'lucide-react'
import { useParams, Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import {
  api, BreachDetailItem, downloadInvestigationBundle, downloadReport, Entity, ImportantAppItem, InvestigationDetail,
  InvestigationMode, PlayCatalogItem, streamInvestigationEvents,
} from '../lib/api'
import { buildFullAISetupPrompt } from '../lib/aiOnboardingPrompt'
import { isCapacitorNative, isTauriRuntime, openExternalUrl, usesEmbeddedAndroidBackend } from '../lib/platform'
import { AuthenticatedImage } from '../components/AuthenticatedImage'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { EmptyState } from '../components/EmptyState'
import { FindingGuideModal } from '../components/FindingGuideModal'
import { AIModePanel } from '../components/AIModePanel'
import { IntelligenceEnginePanel } from '../components/IntelligenceEnginePanel'
import { PalantirImageGeoPanel } from '../components/PalantirImageGeoPanel'

const MapIntelligenceWorkspace = lazy(() =>
  import('../components/MapIntelligenceWorkspace').then((m) => ({ default: m.MapIntelligenceWorkspace })),
)

type WorkspaceTab = 'overview' | 'ai_mode' | 'intel_engine' | 'intelligence' | 'map' | 'timeline' | 'apps' | 'pictures' | 'entities' | 'evidence'

const statusClass: Record<string, string> = {
  running: 'status-running',
  pending: 'status-pending',
  paused: 'status-warning',
  queued: 'status-pending', recovering: 'status-warning',
  completed: 'status-completed',
  partially_completed: 'status-warning',
  failed: 'status-failed',
  cancelled: 'status-muted',
}

function entityIcon(type: string) {
  switch (type) {
    case 'ip': case 'network': case 'asn': return <Network size={15}/>
    case 'email': return <Mail size={15}/>
    case 'username': case 'social_profile': return <AtSign size={15}/>
    case 'image': return <ImageIcon size={15}/>
    case 'app': return <Smartphone size={15}/>
    case 'location': return <MapPin size={15}/>
    case 'port': return <Plug size={15}/>
    case 'breach': case 'vulnerability': case 'threat_indicator': case 'hash': return <ShieldAlert size={15}/>
    case 'phone': return <Phone size={15}/>
    case 'crypto': return <Coins size={15}/>
    case 'organization': return <Building2 size={15}/>
    case 'device': case 'technology': return <Cpu size={15}/>
    case 'person': return <User size={15}/>
    case 'pgp_key': case 'cert': return <KeyRound size={15}/>
    case 'domain': case 'subdomain': case 'url': return <Globe2 size={15}/>
    default: return <Target size={15}/>
  }
}

function pivotParamsFor(entity: Entity): { targetType: string; target: string; title: string } | null {
  const map: Record<string, string> = {
    domain: 'domain', subdomain: 'domain', ip: 'ip', email: 'email', username: 'username',
    image: 'image', phone: 'phone', crypto: 'crypto', person: 'name', organization: 'organization',
    asn: 'asn', cert: 'cert', url: 'url', hash: 'hash',
  }
  if (entity.type in map) {
    const targetType = map[entity.type]
    return { targetType, target: entity.value, title: `${targetType.toUpperCase()} OSINT: ${entity.value}` }
  }
  if (entity.type === 'social_profile') {
    const handle = String(entity.data?.handle || entity.data?.username || '').trim()
    if (handle && /^[A-Za-z0-9._-]{2,64}$/.test(handle)) {
      return { targetType: 'username', target: handle, title: `Username OSINT: @${handle}` }
    }
  }
  return null
}

function EntityExtras({ entity }: { entity: Entity }) {
  const data = entity.data || {}
  const mapUrl = String(data.osm_url || data.map_url || '')
  const reverseSearch = (data.reverse_search && typeof data.reverse_search === 'object') ? (data.reverse_search as Record<string, string>) : null
  const isImageUrl = entity.type === 'image' && (entity.value.startsWith('upload://') || entity.value.startsWith('http://') || entity.value.startsWith('https://'))
  const thumbSrc = entity.type === 'image'
    ? entity.value
    : (typeof data.avatar_url === 'string' && data.avatar_url.startsWith('http')
      ? data.avatar_url
      : (typeof data.icon_url === 'string' && data.icon_url.startsWith('http') ? data.icon_url : ''))

  return <div className="entity-extras">
    {thumbSrc && <AuthenticatedImage className="entity-thumb" source={thumbSrc} alt={entity.label || entity.value} referrerPolicy="no-referrer"/>}
    {entity.type === 'social_profile' && entity.value.startsWith('http') && (
      <a href={entity.value} target="_blank" rel="noreferrer" className="mini-link">Profile <ExternalLink size={11}/></a>
    )}
    {entity.type === 'app' && typeof data.store_url === 'string' && data.store_url && (
      <a href={data.store_url} target="_blank" rel="noreferrer" className="mini-link">App Store <ExternalLink size={10}/></a>
    )}
    {entity.type === 'app' && typeof data.play_url === 'string' && data.play_url && (
      <a href={data.play_url} target="_blank" rel="noreferrer" className="mini-link">Google Play <ExternalLink size={10}/></a>
    )}
    {mapUrl && <a href={mapUrl} target="_blank" rel="noreferrer" className="mini-link">Open map <MapPin size={11}/></a>}
    {entity.type === 'ip' && data.breach_status === 'non_applicable' && (
      <Badge className="status-muted">{String(data.breach_status_label || 'Breach: Non-Applicable (Google Public IP)')}</Badge>
    )}
    {entity.type === 'breach' && Array.isArray(data.data_classes) && data.data_classes.length > 0 && (
      <span className="entity-meta-note">Exposed: {(data.data_classes as string[]).slice(0, 5).join(', ')}</span>
    )}
    {entity.type === 'port' && typeof data.banner === 'string' && data.banner && (
      <span className="entity-meta-note mono">{data.banner.slice(0, 90)}</span>
    )}
    {entity.type === 'crypto' && typeof data.explorers === 'object' && data.explorers !== null && (
      <span className="reverse-links">
        {data.tx_count !== undefined && <span className="entity-meta-note">TXs: {String(data.tx_count)}</span>}
        {Object.entries(data.explorers as Record<string, string>).map(([name, url]) => (
          <a key={name} href={url} target="_blank" rel="noreferrer" className="mini-link">{name} <ExternalLink size={10}/></a>
        ))}
      </span>
    )}
    {isImageUrl && typeof data.width === 'number' && typeof data.height === 'number' && (
      <span className="entity-meta-note">{String(data.format || '')} {data.width}×{data.height} · dHash <code>{String((data.hashes as any)?.dhash || '')}</code></span>
    )}
    {reverseSearch && Object.keys(reverseSearch).length > 0 && (
      <span className="reverse-links">
        {Object.entries(reverseSearch).map(([name, url]) => (
          <a key={name} href={url} target="_blank" rel="noreferrer" className="mini-link">{name.replace('_', ' ')} <ExternalLink size={10}/></a>
        ))}
      </span>
    )}
  </div>
}

export function WorkspacePage() {
  const id = Number(useParams().id)
  const workspaceStatus = useWorkspaceStatusLabel()
  const investigationCapability = useInvestigationExecutionCapability()
  const canRunInvestigation = investigationCapability.status === 'available'
  const [searchParams] = useSearchParams()
  const autoStartError = (useLocation().state as { autoStartError?: string } | null)?.autoStartError
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const tabParam = searchParams.get('tab') as WorkspaceTab | null
  const requestedTab = !canRunInvestigation && tabParam === 'ai_mode' ? null : tabParam
  const requestedEvidenceId = searchParams.get('evidenceId')
  const [activeTab, setActiveTab] = useState<WorkspaceTab>(requestedTab || 'overview')
  const [copiedAiSetup, setCopiedAiSetup] = useState(searchParams.get('copied') === '1')
  const [copiedInvId, setCopiedInvId] = useState(false)
  const [localRunPanel, setLocalRunPanel] = useState<{ id: number; visible: boolean } | null>(null)
  const [expandedEvidence, setExpandedEvidence] = useState<number | null>(
    requestedEvidenceId && /^\d+$/.test(requestedEvidenceId) ? Number(requestedEvidenceId) : null,
  )

  useEffect(() => {
    if (requestedTab) setActiveTab(requestedTab)
    if (requestedEvidenceId && /^\d+$/.test(requestedEvidenceId)) {
      setExpandedEvidence(Number(requestedEvidenceId))
    }
  }, [requestedEvidenceId, requestedTab])
  const [entityFilter, setEntityFilter] = useState<string>('all')
  const [entityQuery, setEntityQuery] = useState('')
  const [runMode, setRunMode] = useState<InvestigationMode>('standard')
  const [aiQuestion, setAiQuestion] = useState('')
  const [aiReply, setAiReply] = useState<{ answer: string; provider: string; evidence_refs?: string[] } | null>(null)
  const [playAppsInput, setPlayAppsInput] = useState('')
  const [liveEvents, setLiveEvents] = useState<string[]>([])
  const [newTargetInput, setNewTargetInput] = useState('')
  const [noteInput, setNoteInput] = useState('')
  const [hypTitle, setHypTitle] = useState('')
  const [hypDesc, setHypDesc] = useState('')
  const [monitorMins, setMonitorMins] = useState(360)
  const [redactExport, setRedactExport] = useState(false)
  const [exportingBundle, setExportingBundle] = useState(false)
  const [bundleExportError, setBundleExportError] = useState('')
  const [guideEntityId, setGuideEntityId] = useState<number | null>(null)
  const [expandedAppRow, setExpandedAppRow] = useState<number | null>(null)
  const [catalogQuery, setCatalogQuery] = useState('')
  const [playLiveMode, setPlayLiveMode] = useState(false)
  const [importantQuery, setImportantQuery] = useState('')
  const [importantCategory, setImportantCategory] = useState('')
  const [importantGamesOnly, setImportantGamesOnly] = useState(false)
  const [aiTargetApp, setAiTargetApp] = useState('')
  const [appFilter, setAppFilter] = useState<'all' | 'accounts' | 'breached' | 'games' | 'developer'>('all')

  const { data, isLoading, error } = useQuery({
    queryKey: ['investigation', id],
    queryFn: () => api<InvestigationDetail>(`/api/v1/investigations/${id}`),
    refetchInterval: (query) => canRunInvestigation &&
      (query.state.data?.investigation.status === 'running' || query.state.data?.investigation.status === 'pending') ? 2500 : false,
  })

  useEffect(() => {
    if (data?.investigation?.mode) setRunMode(data.investigation.mode)
  }, [data?.investigation?.mode])

  // Fetch-based SSE carries bearer auth in a header and resumes with Last-Event-ID;
  // native EventSource cannot set authorization headers without exposing a URL token.
  useEffect(() => {
    if (!id || !canRunInvestigation) return
    const controller = new AbortController()
    streamInvestigationEvents(id, (eventName, data) => {
      try {
        const parsed = JSON.parse(data)
        const p = parsed.payload || {}
        const label = `${parsed.type || eventName}: ${p.module_id || p.status || (p.count ? `${p.count} follow-up(s)` : '')}`
        setLiveEvents((prev) => [label, ...prev].slice(0, 8))
      } catch {
        // Ignore malformed frames; keepalives contain no data frames.
      }
      queryClient.invalidateQueries({ queryKey: ['investigation', id] })
    }, controller.signal)
    return () => controller.abort()
  }, [id, queryClient, canRunInvestigation])

  const run = useMutation({
    mutationFn: () => api(`/api/v1/investigations/${id}/run`, { method: 'POST', body: JSON.stringify({ mode: runMode }) }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['investigation', id] }); queryClient.invalidateQueries({ queryKey: ['investigations'] }) },
  })
  const pauseRun = useMutation({
    mutationFn: () => api(`/api/v1/investigations/${id}/pause`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const resumeRun = useMutation({
    mutationFn: () => api(`/api/v1/investigations/${id}/resume`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const cancel = useMutation({
    mutationFn: () => api(`/api/v1/investigations/${id}/cancel`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const toggleVisibility = useMutation({
    mutationFn: (payload: { is_hidden?: boolean; exclude_from_correlation?: boolean }) =>
      api(`/api/v1/investigations/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['investigation', id] })
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
  const deleteInvestigation = useMutation({
    mutationFn: () => api(`/api/v1/investigations/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['investigations'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      navigate('/investigations')
    },
  })
  const { data: modulesCatalog } = useQuery({
    queryKey: ['modules'],
    queryFn: () => api<{ modules: { id: string; name: string; supported_types: string[] }[] }>('/api/v1/modules'),
  })
  const runModule = useMutation({
    mutationFn: (moduleId: string) => api(`/api/v1/investigations/${id}/modules/${encodeURIComponent(moduleId)}/run`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const addTarget = useMutation({
    mutationFn: (target: string) => api(`/api/v1/investigations/${id}/targets`, { method: 'POST', body: JSON.stringify({ target }) }),
    onSuccess: () => { setNewTargetInput(''); queryClient.invalidateQueries({ queryKey: ['investigation', id] }) },
  })
  const addAnnotation = useMutation({
    mutationFn: (note: string) => api(`/api/v1/investigations/${id}/annotations`, { method: 'POST', body: JSON.stringify({ target_kind: 'investigation', note }) }),
    onSuccess: () => { setNoteInput(''); queryClient.invalidateQueries({ queryKey: ['investigation', id] }) },
  })
  const decideResolution = useMutation({
    mutationFn: ({ resId, decision }: { resId: number; decision: 'accepted' | 'rejected' | 'proposed' }) =>
      api(`/api/v1/resolutions/${resId}/decide`, { method: 'POST', body: JSON.stringify({ decision }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const updateContradiction = useMutation({
    mutationFn: ({ cid, status }: { cid: number; status: 'reviewed' | 'resolved' | 'unresolved' }) =>
      api(`/api/v1/contradictions/${cid}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const updateHypothesis = useMutation({
    mutationFn: ({ hid, status }: { hid: number; status: 'confirmed' | 'refuted' | 'active' }) =>
      api(`/api/v1/hypotheses/${hid}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const createHypothesis = useMutation({
    mutationFn: () => api(`/api/v1/investigations/${id}/hypotheses`, { method: 'POST', body: JSON.stringify({ title: hypTitle, description: hypDesc, confidence: 0.6 }) }),
    onSuccess: () => { setHypTitle(''); setHypDesc(''); queryClient.invalidateQueries({ queryKey: ['investigation', id] }) },
  })
  const saveMonitoring = useMutation({
    mutationFn: (enabled: boolean) => api(`/api/v1/investigations/${id}/monitoring`, { method: 'POST', body: JSON.stringify({ interval_minutes: monitorMins, budget_tasks: 20, enabled }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const refreshSummary = useMutation({
    mutationFn: () => api(`/api/v1/investigations/${id}/summary`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['investigation', id] }),
  })
  const askAnalyst = useMutation({
    mutationFn: (question: string) => api<{ answer: string; provider: string; evidence_refs?: string[] }>(`/api/v1/investigations/${id}/analyst`, { method: 'POST', body: JSON.stringify({ question }) }),
    onSuccess: (res) => setAiReply(res),
  })
  const importPlayApps = useMutation({
    mutationFn: (rawText: string) => api(`/api/v1/investigations/${id}/import-play-apps`, { method: 'POST', body: JSON.stringify({ raw_text: rawText }) }),
    onSuccess: () => { setPlayAppsInput(''); queryClient.invalidateQueries({ queryKey: ['investigation', id] }) },
  })
  const { data: playCatalog } = useQuery({
    queryKey: ['play-catalog', catalogQuery],
    queryFn: () => api<{ total_packages: number; catalog_available: boolean; items: PlayCatalogItem[] }>(`/api/v1/apps/catalog?q=${encodeURIComponent(catalogQuery)}&limit=24`),
    enabled: canRunInvestigation && activeTab === 'apps' && !playLiveMode,
  })
  const { data: playLive } = useQuery({
    queryKey: ['play-live', catalogQuery],
    queryFn: () => api<{ total: number; catalog_size: number; items: { name: string; play_package: string; play_url: string; developer?: string; category?: string; installs?: number; source?: string }[] }>(
      `/api/v1/apps/play-live?q=${encodeURIComponent(catalogQuery)}&limit=24`,
    ),
    enabled: canRunInvestigation && activeTab === 'apps' && playLiveMode && catalogQuery.trim().length > 0,
  })
  const { data: importantAppsData } = useQuery({
    queryKey: ['important-apps', importantQuery, importantCategory, importantGamesOnly],
    queryFn: () => api<{ total: number; categories: string[]; items: ImportantAppItem[] }>(
      `/api/v1/apps/important?q=${encodeURIComponent(importantQuery)}&category=${encodeURIComponent(importantCategory)}&games_only=${importantGamesOnly}&limit=120`,
    ),
    enabled: activeTab === 'apps',
  })

  const submitAiQuestion = (event: FormEvent) => {
    event.preventDefault()
    if (aiQuestion.trim().length >= 2) askAnalyst.mutate(aiQuestion.trim())
  }

  if (isLoading) return <div className="loading-state">Loading investigation...</div>
  if (error || !data) {
    return <div className="page-stack"><Link to="/investigations" className="back-link"><ArrowLeft size={15}/> Investigations</Link><Card><EmptyState icon={<ShieldAlert size={22}/>} title="Investigation unavailable" description={(error as Error)?.message || 'This workspace could not be loaded.'}/></Card></div>
  }

  const item = data.investigation
  const localAndroid = usesEmbeddedAndroidBackend()
  const running = !localAndroid && ['running', 'pending'].includes(item.status)
  const localReviewSaved = data.evidence.some((entry) => entry.module_id === 'local.case_review')
  const caseStatus = localAndroid && item.status === 'pending'
    ? (localReviewSaved ? 'Local review saved' : 'Created') : item.status.replace(/_/g, ' ')
  const revealLocalRun = localRunPanel?.id === item.id ? localRunPanel.visible : Boolean(autoStartError
    || ['queued', 'running', 'recovering'].includes(item.status) || searchParams.has('localRun'))
  const paused = item.status === 'paused'
  const relationships = data.relationships || []
  const contradictions = data.contradictions || []
  const hypotheses = data.hypotheses || []
  const resolutions = data.resolutions || []
  const timeline = data.timeline || []
  const tasks = data.tasks || []
  const targets = data.targets || []
  const annotations = data.annotations || []
  const entityTypes = Array.from(new Set(data.entities.map((e) => e.type))).sort()
  const qLower = entityQuery.trim().toLowerCase()
  const visibleEntities = (entityFilter === 'all' ? data.entities : data.entities.filter((e) => e.type === entityFilter))
    .filter((e) => !qLower || `${e.label || ''} ${e.value} ${e.type}`.toLowerCase().includes(qLower))
  const visibleRelationships = !qLower
    ? relationships
    : relationships.filter((r) => `${r.source} ${r.type} ${r.target} ${r.explanation}`.toLowerCase().includes(qLower))
  const hasLegacyProfiles = data.entities.some(entity =>
    entity.type === 'social_profile'
    && ['Thingiverse', '500px'].includes(String(entity.data?.platform))
    && !entity.data?.match_method,
  )
  const summary = data.ai_summary
  const corr = summary?.correlations || {}
  const crossMatches = corr.cross_investigation_matches || []
  const riskSignals = corr.risk_signals || []
  const recommendedPivots = corr.recommended_pivots || []
  const appMatrix = corr.app_matrix || []
  const latestModuleEvidence = (moduleId: string) => [...data.evidence]
    .filter((record) => record.module_id === moduleId)
    .sort((a, b) => new Date(b.collected_at).getTime() - new Date(a.collected_at).getTime())[0]
  const emailPlatformReport = latestModuleEvidence('email.platforms')?.data as any
  const emailDirectChecks: any[] = Array.isArray(emailPlatformReport?.platforms) ? emailPlatformReport.platforms : []
  const usernamePlatformRuns = data.evidence
    .filter((record) => record.module_id === 'username.platforms')
    .map((record) => record.data as any)
  const usernameProfileChecks = usernamePlatformRuns.flatMap((report) =>
    Array.isArray(report?.profiles) ? report.profiles.map((profile: any) => ({ ...profile, searched_handle: report.username || '' })) : [],
  )
  const emailBreachReport = latestModuleEvidence('email.breaches')?.data as any
  const emailBreachItems: any[] = Array.isArray(emailBreachReport?.breaches) ? emailBreachReport.breaches : []

  const possibleNames = data.entities.filter((e) => e.type === 'person')
  const discoveredUsernames = data.entities.filter((e) => e.type === 'username')
  const discoveredEmails = data.entities.filter((e) => e.type === 'email')
  const discoveredOrgs = data.entities.filter((e) => e.type === 'organization')
  const discoveredLocations = data.entities.filter((e) => e.type === 'location')
  const socialDeepProfiles = (() => {
    const list: any[] = []
    for (const ev of data.evidence || []) {
      if (ev.module_id === 'social.deep_extract' && Array.isArray((ev.data as any)?.profiles)) {
        for (const p of (ev.data as any).profiles) {
          if (['found', 'partial', 'auth_gated', 'anti_bot_blocked'].includes(String(p?.status || ''))) {
            list.push(p)
          }
        }
      }
    }
    return list
  })()
  const galleryImages = (() => {
    const seen = new Set<string>()
    const list: { src: string; title: string; subtitle: string; entity: Entity }[] = []
    for (const ent of data.entities) {
      if (ent.type === 'image') {
        const src = ent.value
        if (src && !seen.has(src)) {
          seen.add(src)
          const d = ent.data || {}
          const metaParts: string[] = []
          if (typeof d.width === 'number' && typeof d.height === 'number') metaParts.push(`${d.width}×${d.height}`)
          if (d.platform) metaParts.push(String(d.platform))
          if (d.app) metaParts.push(`App: ${String(d.app)}`)
          if ((d.gps as any)?.lat != null) metaParts.push(`GPS ${(d.gps as any).lat}, ${(d.gps as any).lon}`)
          list.push({ src, title: ent.label || 'Image', subtitle: metaParts.join(' · ') || 'Discovered image', entity: ent })
        }
      } else if (ent.type === 'social_profile' && typeof ent.data?.avatar_url === 'string' && ent.data.avatar_url.startsWith('http')) {
        const src = ent.data.avatar_url
        if (!seen.has(src)) {
          seen.add(src)
          list.push({ src, title: ent.label || 'Profile avatar', subtitle: String(ent.data.platform || 'social'), entity: ent })
        }
      }
    }
    return list
  })()

  return <div className="page-stack">
    <Link to="/investigations" className="back-link"><ArrowLeft size={15}/> All investigations</Link>
    <header className="workspace-heading">
      <div>
        <div className="eyebrow row-actions">
          <span>INVESTIGATION ID #{item.id} · #{item.public_id.slice(0, 8).toUpperCase()}</span>
          <button
            type="button"
            className="mini-link"
            onClick={() => {
              navigator.clipboard?.writeText(String(item.id))
              setCopiedInvId(true)
              setTimeout(() => setCopiedInvId(false), 1600)
            }}
          >
            {copiedInvId ? `Copied ID #${item.id}!` : `Copy ID #${item.id}`}
          </button>
        </div>
        <h1>{item.title}</h1>
        <p className="workspace-target">
          <Target size={14} aria-hidden="true"/>
          <span className="mono workspace-target-value">{item.target}</span>
          <span className="workspace-target-details">{item.target_type.toUpperCase()} · {item.mode || 'standard'}</span>
        </p>
      </div>
      <div className="workspace-actions">
        {canRunInvestigation && <select className="input mode-select" value={runMode} onChange={(e) => setRunMode(e.target.value as InvestigationMode)} disabled={running}>
          <option value="quick">Quick Scan</option>
          <option value="standard">Standard</option>
          <option value="deep">Deep (Multi-hop)</option>
          <option value="targeted">Targeted</option>
          <option value="monitoring">Monitoring</option>
          <option value="manual">Manual</option>
        </select>}
        <Link className="btn btn-secondary" to={`/investigations/${id}/graph`}><GitFork size={15}/> Graph 2.0</Link>
        <Link className="btn btn-secondary" to={`/investigations/${id}/map`}><MapPin size={15}/> Map Intelligence</Link>
        <Button variant="secondary" disabled={exportingBundle} onClick={async () => {
          setExportingBundle(true)
          setBundleExportError('')
          try { await downloadInvestigationBundle(id) }
          catch (err) { setBundleExportError(err instanceof Error ? err.message : 'Portable export failed') }
          finally { setExportingBundle(false) }
        }}>
          <Download size={15}/> {exportingBundle ? 'Exporting...' : 'Portable export'}
        </Button>
        <Badge>{workspaceStatus}</Badge>
        <Badge className={statusClass[item.status] || ''}><i className="badge-dot"/>{caseStatus}</Badge>
        {canRunInvestigation && running && <>
          <Button variant="secondary" onClick={() => pauseRun.mutate()} disabled={pauseRun.isPending}><PauseCircle size={15}/> Pause</Button>
          <Button variant="danger" onClick={() => cancel.mutate()} disabled={cancel.isPending}><StopCircle size={15}/> Cancel</Button>
        </>}
        {canRunInvestigation && paused && <>
          <Button onClick={() => resumeRun.mutate()} disabled={resumeRun.isPending}><Play size={15}/> Resume</Button>
          <Button variant="danger" onClick={() => cancel.mutate()} disabled={cancel.isPending}><StopCircle size={15}/> Cancel</Button>
        </>}
        {localAndroid && (
          <Button aria-expanded={revealLocalRun} aria-controls="local-run-panel"
            onClick={() => setLocalRunPanel({ id: item.id, visible: !revealLocalRun })}>
            <Play size={15}/> Investigation run
          </Button>
        )}
        {canRunInvestigation && !running && !paused && (
          <Button onClick={() => run.mutate()} disabled={run.isPending}><Play size={15}/> {run.isPending ? 'Queuing...' : item.status === 'completed' || item.status === 'partially_completed' ? 'Run adaptive scan' : 'Start collection'}</Button>
        )}
        <Button
          size="sm"
          variant="secondary"
          disabled={toggleVisibility.isPending}
          title={item.is_hidden ? 'Unhide and re-enable cross-investigation correlation' : 'Hide from list and exclude from cross-investigation correlation'}
          onClick={() => toggleVisibility.mutate({ is_hidden: !item.is_hidden, exclude_from_correlation: !item.is_hidden })}
        >
          {item.is_hidden ? <Eye size={13}/> : <EyeOff size={13}/>} {item.is_hidden ? 'Unhide' : 'Hide & mute correlation'}
        </Button>
        <Button
          size="sm"
          variant="danger"
          disabled={deleteInvestigation.isPending}
          onClick={() => { if (window.confirm(`Delete investigation "${item.title}"? This permanently removes all entities, evidence, and reports.`)) deleteInvestigation.mutate() }}
        >
          <Trash2 size={13}/> Delete
        </Button>
      </div>
    </header>
    {localAndroid && (
      <div id="local-run-panel" hidden={!revealLocalRun}>
        <EmbeddedInvestigation key={item.id} caseId={item.id} target={item.target}
          targetType={item.target_type} autoStartError={autoStartError} onViewEvidence={() => setActiveTab('evidence')} />
      </div>
    )}
    {!localAndroid && autoStartError && <p className="form-error" role="alert">{autoStartError}</p>}
    {bundleExportError && <div className="error-message" role="alert">{bundleExportError}</div>}

    {canRunInvestigation && item.ai_mode === 'ai_only' && (
      <div className="ai-setup-card">
        <div className="ai-setup-card-head">
          <b><BrainCircuit size={14}/> Full AI Mode Active — Investigation ID #{item.id} ({item.target})</b>
          <div className="row-actions">
            <button
              type="button"
              className="pivot-btn active"
              onClick={() => {
                navigator.clipboard?.writeText(buildFullAISetupPrompt({ investigationId: item.id, target: item.target, targetType: item.target_type }))
                setCopiedAiSetup(true)
                setTimeout(() => setCopiedAiSetup(false), 1600)
              }}
            >
              {copiedAiSetup ? `Copied Setup Prompt (#${item.id})!` : `Copy Agent Setup Prompt (ID #${item.id})`}
            </button>
            {activeTab !== 'ai_mode' && (
              <button type="button" className="pivot-btn" onClick={() => setActiveTab('ai_mode')}>Open AI Mode &amp; Task Prompts</button>
            )}
          </div>
        </div>
        <small className="muted">
          Tell your AI agent to lock onto <code>Investigation ID #{item.id}</code> — click <b>Copy Agent Setup Prompt (ID #{item.id})</b> so it connects via <code>argus mcp</code> / <code>argus ai</code> with the exact ID and target pre-filled.
        </small>
      </div>
    )}

    {(item.is_hidden || item.exclude_from_correlation) && (
      <div className="description-banner">
        <EyeOff size={13}/> <b>{item.is_hidden ? 'Hidden' : 'Excluded from correlation'}:</b> This investigation is excluded from cross-investigation correlations and entity resolution matches.
      </div>
    )}

    {liveEvents.length > 0 && running && (
      <div className="live-ticker">
        <i className="status-dot"/> <b>Live engine stream:</b> <span>{liveEvents[0]}</span>
      </div>
    )}

    {item.description && <div className="description-banner">{item.description}</div>}

    {canRunInvestigation && item.target_type === 'email' && (
      <GoogleOwnerPanel investigationId={item.id} target={item.target} evidence={data.evidence} onCollected={() => queryClient.invalidateQueries({ queryKey: ['investigation', id] })}/>
    )}

    <div className="targets-strip">
      {targets.map((t) => <Badge key={t.id}>{t.target_type}: {t.target} {t.is_primary ? '(primary)' : ''}</Badge>)}
      <form className="inline-add-target" onSubmit={(e) => { e.preventDefault(); if (newTargetInput.trim()) addTarget.mutate(newTargetInput.trim()) }}>
        <Input value={newTargetInput} onChange={(e) => setNewTargetInput(e.target.value)} placeholder="Add related indicator to workspace..."/>
        <Button size="sm" variant="secondary" type="submit" disabled={!newTargetInput.trim() || addTarget.isPending}><Plus size={13}/> Add target</Button>
      </form>
    </div>

    <div className="brief-strip" aria-label="Investigation situation brief">
      <div className="brief-cell">
        <span>1. Investigating</span>
        <b>{item.target}</b>
        <small>{item.target_type.toUpperCase()} · {targets.length} target(s)</small>
      </div>
      <div className="brief-cell">
        <span>2. Engine &amp; Agents</span>
        <b>{running ? 'Collection running' : paused ? 'Paused' : caseStatus}</b>
        <small>{localAndroid ? 'On-device · local queue' : `${tasks.filter((t) => t.status === 'running' || t.status === 'queued').length} active task(s) · AI: ${item.ai_mode || 'hybrid'}`}</small>
      </div>
      <div className="brief-cell">
        <span>3. Sources Consulted</span>
        <b>{(data.module_runs || []).length} collector run(s)</b>
        <small>{(data.module_runs || []).filter((r) => r.status === 'completed').length} completed · {(data.module_runs || []).filter((r) => r.status === 'failed').length} failed</small>
      </div>
      <div className="brief-cell">
        <span>4. Verified vs Uncertain</span>
        <b>{data.entities.filter((e) => e.confidence >= 0.8).length} high-conf · {hypotheses.length} hypotheses</b>
        <small>{contradictions.filter((c) => c.status === 'unresolved').length} conflict(s) · {recommendedPivots.length} suggested pivot(s)</small>
      </div>
    </div>

    <div className="stats-grid workspace-stats">
      <Metric label="Entities" value={data.entities.length}/>
      <Metric label="Relationships" value={relationships.length}/>
      <Metric label="Hypotheses" value={hypotheses.length}/>
      <Metric label="Contradictions" value={contradictions.filter((c) => c.status === 'unresolved').length}/>
      <Metric label="Evidence" value={data.evidence.length}/>
    </div>
    {run.error && <div className="error-message">{run.error.message}</div>}

    {hasLegacyProfiles && <p className="description-banner">
      This case contains older Thingiverse or 500px matches. Treat them and any linked images as unverified. A new lookup requires evidence of the exact handle. Refresh the summary to drop old account and image recommendations.
    </p>}

    <div className="workspace-tabs">
      <button className={activeTab === 'overview' ? 'active' : ''} onClick={() => setActiveTab('overview')}>{canRunInvestigation ? 'Overview & AI' : 'Overview'}</button>
      {canRunInvestigation && <button className={activeTab === 'ai_mode' ? 'active' : ''} onClick={() => setActiveTab('ai_mode')}>AI Mode & Agents</button>}
      <button className={activeTab === 'intel_engine' ? 'active' : ''} onClick={() => setActiveTab('intel_engine')}>Extraction & Decoding</button>
      <button className={activeTab === 'intelligence' ? 'active' : ''} onClick={() => setActiveTab('intelligence')}>Hypotheses, Conflicts & Matches ({hypotheses.length + contradictions.length + resolutions.length})</button>
      <button className={activeTab === 'map' ? 'active' : ''} onClick={() => setActiveTab('map')}>Map Intelligence ({discoveredLocations.length})</button>
      <button className={activeTab === 'timeline' ? 'active' : ''} onClick={() => setActiveTab('timeline')}>Timeline & Monitoring ({timeline.length})</button>
      <button className={activeTab === 'apps' ? 'active' : ''} onClick={() => setActiveTab('apps')}>Apps, Play Games & GitHub ({appMatrix.length})</button>
      <button className={activeTab === 'pictures' ? 'active' : ''} onClick={() => setActiveTab('pictures')}>Pictures ({galleryImages.length})</button>
      <button className={activeTab === 'entities' ? 'active' : ''} onClick={() => setActiveTab('entities')}>Entities ({data.entities.length})</button>
      <button className={activeTab === 'evidence' ? 'active' : ''} onClick={() => setActiveTab('evidence')}>Planner & Evidence ({data.evidence.length})</button>
    </div>

    {canRunInvestigation && activeTab === 'ai_mode' && (
      <AIModePanel key={`aimode-${id}-${aiTargetApp}`} investigationId={id} initialTargetApp={aiTargetApp} target={item.target} targetType={item.target_type}/>
    )}

    {activeTab === 'intel_engine' && (
      <IntelligenceEnginePanel investigationId={id}/>
    )}

    {activeTab === 'map' && (
      <Suspense fallback={<Card><div className="empty-inline">Loading Map Intelligence...</div></Card>}>
        <MapIntelligenceWorkspace investigationId={id}/>
      </Suspense>
    )}

    {activeTab === 'overview' && <>
      <Card className="ai-brief-card">
        <div className="card-heading">
          <div className="ai-brief-title">
            <div className="ai-brief-icon"><BrainCircuit size={17}/></div>
            <div><h2>AI correlation & executive summary</h2><p>Separates verified observations from competing hypotheses, contradictions, and recommended pivots</p></div>
          </div>
          <div className="ai-brief-actions">
            <Badge>{(summary?.provider || 'local-correlated-analyst').replace(/-/g, ' ')}</Badge>
            <Button size="sm" variant="secondary" onClick={() => refreshSummary.mutate()} disabled={refreshSummary.isPending}>
              <RefreshCw size={13}/> {refreshSummary.isPending ? 'Correlating...' : 'Refresh summary'}
            </Button>
          </div>
        </div>
        <pre className="ai-summary-body">{summary?.summary_text || 'Start collection to generate an automated correlated summary.'}</pre>

        {(crossMatches.length > 0 || riskSignals.length > 0 || recommendedPivots.length > 0) && (
          <div className="ai-subgrid">
            {crossMatches.length > 0 && (
              <div className="ai-subpanel">
                <b>Cross-investigation correlations ({crossMatches.length})</b>
                <div className="corr-list">{crossMatches.slice(0, 6).map((m, idx) => <Link key={idx} to={`/investigations/${m.investigation_id}`} className="corr-item"><code>{m.entity_type}: {m.value}</code><small>{m.reason} → {m.investigation_title}</small></Link>)}</div>
              </div>
            )}
            {riskSignals.length > 0 && (
              <div className="ai-subpanel">
                <b>Risk & exposure signals ({riskSignals.length})</b>
                <div className="risk-list">{riskSignals.slice(0, 6).map((sig, idx) => <div key={idx} className="risk-item"><Badge className={sig.severity === 'high' ? 'status-failed' : sig.severity === 'medium' ? 'status-warning' : 'status-muted'}>{sig.severity}</Badge><span><b>{sig.category}:</b> {sig.detail}</span></div>)}</div>
              </div>
            )}
            {recommendedPivots.length > 0 && (
              <div className="ai-subpanel">
                <b>Recommended pivots ({recommendedPivots.length})</b>
                <div className="pivot-chips">{recommendedPivots.slice(0, 6).map((piv, idx) => <button key={idx} className="pivot-btn" title={piv.reason} onClick={() => navigate(`/investigations?new=1&targetType=${encodeURIComponent(piv.target_type)}&target=${encodeURIComponent(piv.target)}&title=${encodeURIComponent(piv.title)}`)}><SearchCheck size={12}/> [{piv.target_type}] {piv.target}</button>)}</div>
              </div>
            )}
          </div>
        )}

        {canRunInvestigation && <div className="inline-analyst-box">
          <div className="inline-analyst-prompts">
            {['Correlate everything and show links', 'What contradicts current hypotheses?', 'What breaches or risks were found?', 'What pivots should I run next?'].map((q) => (
              <button key={q} type="button" onClick={() => { setAiQuestion(q); askAnalyst.mutate(q) }}>{q}</button>
            ))}
          </div>
          <form className="inline-ask-form" onSubmit={submitAiQuestion}>
            <input className="input" value={aiQuestion} onChange={(e) => setAiQuestion(e.target.value)} placeholder="Ask AI analyst about correlations, hypotheses, contradictions, risks, or pivots..."/>
            <Button type="submit" size="sm" disabled={askAnalyst.isPending || aiQuestion.trim().length < 2}><Sparkles size={13}/> {askAnalyst.isPending ? 'Analyzing...' : 'Ask AI'} <ArrowUp size={13}/></Button>
          </form>
          {askAnalyst.error && <div className="error-message">{askAnalyst.error.message}</div>}
          {aiReply && <div className="inline-ai-reply"><div className="answer-heading"><span><Sparkles size={13}/> ANALYST ANSWER</span><small>{aiReply.provider.replace(/-/g, ' ')}</small></div><pre>{aiReply.answer}</pre></div>}
        </div>}
      </Card>

      {(possibleNames.length > 0 || discoveredUsernames.length > 0 || discoveredEmails.length > 0 || discoveredOrgs.length > 0 || discoveredLocations.length > 0) && (
        <Card className="evidence-card">
          <div className="card-heading"><div><h2>Identity dossier</h2><p>Names, handles, emails, organizations and locations across sources</p></div><Link className="text-link" to={`/investigations/${id}/graph`}>Open graph <GitFork size={14}/></Link></div>
          <div className="dossier-grid">
            {possibleNames.length > 0 && <div className="dossier-block"><span>POSSIBLE NAMES ({possibleNames.length})</span><div className="dossier-chips">{possibleNames.map((p) => <button key={p.id} className="pivot-btn" onClick={() => navigate(`/investigations?new=1&targetType=name&target=${encodeURIComponent(p.value)}&title=${encodeURIComponent(`Name OSINT: ${p.value}`)}`)}>{p.value} <SearchCheck size={11}/></button>)}</div></div>}
            {discoveredUsernames.length > 0 && <div className="dossier-block"><span>USERNAMES ({discoveredUsernames.length})</span><div className="dossier-chips">{discoveredUsernames.map((u) => <button key={u.id} className="pivot-btn" onClick={() => navigate(`/investigations?new=1&targetType=username&target=${encodeURIComponent(u.value)}&title=${encodeURIComponent(`Username OSINT: @${u.value}`)}`)}>@{u.value} <SearchCheck size={11}/></button>)}</div></div>}
            {discoveredEmails.length > 0 && <div className="dossier-block"><span>EMAILS ({discoveredEmails.length})</span><div className="dossier-chips">{discoveredEmails.map((em) => <button key={em.id} className="pivot-btn" onClick={() => navigate(`/investigations?new=1&targetType=email&target=${encodeURIComponent(em.value)}&title=${encodeURIComponent(`Email OSINT: ${em.value}`)}`)}>{em.value} <SearchCheck size={11}/></button>)}</div></div>}
            {(discoveredOrgs.length > 0 || discoveredLocations.length > 0) && <div className="dossier-block"><span>ORGANIZATIONS & LOCATIONS</span><div className="dossier-chips">{discoveredOrgs.map((o) => <Badge key={o.id}>{o.value}</Badge>)}{discoveredLocations.map((l) => <Badge key={l.id}>{l.value}</Badge>)}</div></div>}
          </div>
        </Card>
      )}

      {socialDeepProfiles.length > 0 && (
        <Card className="evidence-card">
          <div className="card-heading">
            <div><h2>Social Activity, Posts &amp; Engagement ({socialDeepProfiles.length} platforms)</h2><p>Publicly extracted posts, captions, likes/reactions, comments, shares, reposts, hashtags, and transparent auth/bot boundary states.</p></div>
          </div>
          <div className="social-feed-grid">
            {socialDeepProfiles.map((prof, idx) => {
              const allItems = [...(prof.posts || []), ...(prof.reposts || []), ...(prof.comments || [])]
              return (
                <div key={`${prof.platform}-${idx}`} className="social-platform-card">
                  <div className="social-platform-head">
                    <div className="row-actions">
                      {prof.avatar_url && <img src={prof.avatar_url} alt={prof.platform} className="entity-thumb" referrerPolicy="no-referrer"/>}
                      <div>
                        <b>{prof.platform} {prof.handle ? `(@${prof.handle})` : ''}</b>
                        {prof.display_name && <small>{prof.display_name}</small>}
                      </div>
                    </div>
                    <div className="row-actions">
                      <Badge className={prof.status === 'found' ? 'status-completed' : 'status-warning'}>{prof.status}</Badge>
                      {prof.url && <a className="mini-link" href={prof.url} target="_blank" rel="noreferrer">Open <ExternalLink size={10}/></a>}
                    </div>
                  </div>
                  {prof.bio && <p className="social-bio">{prof.bio}</p>}
                  {prof.note && <small className="muted">{prof.note}</small>}
                  {prof.metrics && (
                    <div className="row-actions">
                      {Object.entries(prof.metrics).filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => (
                        <Badge key={k}>{k.replace(/_/g, ' ')}: {typeof v === 'number' ? v.toLocaleString() : String(v)}</Badge>
                      ))}
                    </div>
                  )}
                  {prof.availability && (
                    <div className="row-actions">
                      {Object.entries(prof.availability).map(([k, v]) => (
                        <span key={k} className="entity-meta-note">{k}: <code>{String(v)}</code></span>
                      ))}
                    </div>
                  )}
                  {allItems.length > 0 && (
                    <div className="social-posts-list">
                      {allItems.slice(0, 6).map((post: any, pIdx: number) => (
                        <div key={`${post.id}-${pIdx}`} className="social-post-item">
                          <div className="row-actions" style={{ justifyContent: 'space-between' }}>
                            <Badge>{post.type || 'post'}</Badge>
                            {post.created_at && <small className="muted">{String(post.created_at).slice(0, 16).replace('T', ' ')}</small>}
                          </div>
                          {post.text && <p>{post.text}</p>}
                          <div className="row-actions">
                            {post.likes != null && <small className="mono">♥ {Number(post.likes).toLocaleString()}</small>}
                            {post.comments != null && <small className="mono">💬 {Number(post.comments).toLocaleString()}</small>}
                            {post.reposts != null && <small className="mono">↻ {Number(post.reposts).toLocaleString()}</small>}
                            {post.shares != null && <small className="mono">↗ {Number(post.shares).toLocaleString()}</small>}
                            {post.views != null && <small className="mono">👁 {Number(post.views).toLocaleString()}</small>}
                            {post.url && <a className="mini-link" href={post.url} target="_blank" rel="noreferrer">Post <ExternalLink size={9}/></a>}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </Card>
      )}

      <Card className="evidence-card">
        <div className="card-heading"><div><h2><MessageSquarePlus size={15}/> Analyst annotations ({annotations.length})</h2><p>Record analytical notes and hypotheses tied to this investigation</p></div></div>
        <form className="inline-ask-form" onSubmit={(e) => { e.preventDefault(); if (noteInput.trim()) addAnnotation.mutate(noteInput.trim()) }}>
          <input className="input" value={noteInput} onChange={(e) => setNoteInput(e.target.value)} placeholder="Add an analyst note..."/>
          <Button size="sm" type="submit" disabled={!noteInput.trim() || addAnnotation.isPending}>Save note</Button>
        </form>
        {annotations.length > 0 && <div className="run-list" style={{marginTop:'10px'}}>{annotations.map((a) => <div key={a.id} className="run-item"><div><b>{a.note}</b><small>{new Date(a.created_at).toLocaleString()}</small></div><Badge>{a.target_kind}</Badge></div>)}</div>}
      </Card>
    </>}

    {activeTab === 'intelligence' && <>
      <Card className="evidence-card">
        <div className="card-heading"><div><h2><Lightbulb size={16}/> Competing hypotheses ({hypotheses.length})</h2><p>Hypotheses are explicitly separated from verified facts and scored against supporting/contradicting evidence.</p></div></div>
        {hypotheses.length ? hypotheses.map((h) => (
          <div key={h.id} className="intel-panel-card">
            <div className="card-heading">
              <div><b>{h.title}</b><small>{h.hypothesis_type} · Support score {Math.round(h.confidence * 100)}/100</small></div>
              <div className="workspace-actions">
                <Badge className={h.status === 'confirmed' ? 'status-completed' : h.status === 'refuted' ? 'status-failed' : 'status-pending'}>{h.status}</Badge>
                {h.probability_label && (
                  <Badge className={`prob-badge prob-${h.probability_level || 'moderate'}`}>{h.probability_label}</Badge>
                )}
                <button className="pivot-btn" onClick={() => updateHypothesis.mutate({ hid: h.id, status: 'confirmed' })}><Check size={11}/> Confirm</button>
                <button className="pivot-btn" onClick={() => updateHypothesis.mutate({ hid: h.id, status: 'refuted' })}><X size={11}/> Refute</button>
              </div>
            </div>
            <p>{h.description}</p>
            <small className="muted">Supporting: {h.supporting_evidence_ids.map((eid) => `E${eid}`).join(', ') || 'none'} · Missing: {h.missing_evidence.join('; ') || 'none'}</small>
          </div>
        )) : <EmptyState icon={<Lightbulb size={20}/>} title="No hypotheses yet" description="Run collection to generate competing evidence-backed hypotheses."/>}
        <form className="modal-form" style={{marginTop:'14px'}} onSubmit={(e) => { e.preventDefault(); if (hypTitle.trim() && hypDesc.trim()) createHypothesis.mutate() }}>
          <div className="form-two">
            <Input value={hypTitle} onChange={(e) => setHypTitle(e.target.value)} placeholder="New hypothesis title..."/>
            <Input value={hypDesc} onChange={(e) => setHypDesc(e.target.value)} placeholder="Hypothesis explanation & assumptions..."/>
          </div>
          <Button size="sm" type="submit" disabled={!hypTitle.trim() || !hypDesc.trim() || createHypothesis.isPending}>Add analyst hypothesis</Button>
        </form>
      </Card>

      <Card className="evidence-card">
        <div className="card-heading"><div><h2><AlertTriangle size={16}/> Contradictions & historical drift ({contradictions.length})</h2><p>Conflicting source claims are preserved explicitly rather than silently overwriting older evidence.</p></div></div>
        {contradictions.length ? contradictions.map((c) => (
          <div key={c.id} className="intel-panel-card">
            <div className="card-heading">
              <div><b>{c.title}</b><small>{c.category} · Evidence: {c.evidence_ids.map((eid) => `E${eid}`).join(', ')}</small></div>
              <div className="workspace-actions">
                <Badge className={c.severity === 'high' ? 'status-failed' : 'status-warning'}>{c.severity}</Badge>
                <Badge>{c.status}</Badge>
                {c.status !== 'resolved' && <button className="pivot-btn" onClick={() => updateContradiction.mutate({ cid: c.id, status: 'resolved' })}><Check size={11}/> Mark resolved</button>}
              </div>
            </div>
            <p>{c.explanation}</p>
          </div>
        )) : <div className="empty-inline">No contradictions detected across collected evidence.</div>}
      </Card>

      <Card className="evidence-card">
        <div className="card-heading"><div><h2>Probabilistic entity resolution ({resolutions.length})</h2><p>Weighted multi-signal match candidates across entities and workspaces — reversible analyst decisions.</p></div></div>
        {resolutions.length ? resolutions.map((r) => (
          <div key={r.id} className="intel-panel-card">
            <div className="card-heading">
              <div><b>[{r.source_entity.type}] {r.source_entity.value} ↔ [{r.target_entity.type}] {r.target_entity.value}</b><small>{r.classification.replace(/_/g, ' ')} · {Math.round(r.confidence * 100)}% · Target workspace: {r.target_investigation.title}</small></div>
              <div className="workspace-actions">
                <Badge className={r.decision_state === 'accepted' ? 'status-completed' : r.decision_state === 'rejected' ? 'status-failed' : 'status-pending'}>{r.decision_state}</Badge>
                {r.probability_label && (
                  <Badge className={`prob-badge prob-${r.probability_level || 'moderate'}`}>{r.probability_label}</Badge>
                )}
                <button className="pivot-btn" onClick={() => decideResolution.mutate({ resId: r.id, decision: 'accepted' })}><Check size={11}/> Accept</button>
                <button className="pivot-btn" onClick={() => decideResolution.mutate({ resId: r.id, decision: 'rejected' })}><X size={11}/> Reject</button>
                {r.decision_state !== 'proposed' && <button className="pivot-btn" onClick={() => decideResolution.mutate({ resId: r.id, decision: 'proposed' })}><RotateCcw size={11}/> Undo</button>}
              </div>
            </div>
            <p>{r.explanation}</p>
          </div>
        )) : <div className="empty-inline">No cross-entity resolution candidates proposed yet.</div>}
      </Card>
    </>}

    {activeTab === 'timeline' && <>
      {canRunInvestigation && <Card className="evidence-card">
        <div className="card-heading"><div><h2><Clock size={16}/> Continuous monitoring & snapshot schedule</h2><p>Configure periodic re-collection budgets and detect corroborated infrastructure/identity changes.</p></div>
          <Badge className={data.monitoring?.enabled ? 'status-completed' : 'status-muted'}>{data.monitoring?.enabled ? `Every ${data.monitoring.interval_minutes}m` : 'Disabled'}</Badge>
        </div>
        <div className="inline-ask-form">
          <Input type="number" min={5} max={43200} value={monitorMins} onChange={(e) => setMonitorMins(Number(e.target.value))} style={{maxWidth:'140px'}}/>
          <span className="muted">minutes interval</span>
          <Button size="sm" onClick={() => saveMonitoring.mutate(true)} disabled={saveMonitoring.isPending}>Enable monitoring</Button>
          {data.monitoring?.enabled && <Button size="sm" variant="secondary" onClick={() => saveMonitoring.mutate(false)}>Disable</Button>}
        </div>
      </Card>}
      <Card className="evidence-card">
        <div className="card-heading"><div><h2>Temporal intelligence timeline</h2><p>Chronological record of collections, snapshot diffs, and corroborated changes</p></div><Badge>{timeline.length} events</Badge></div>
        {timeline.length ? <div className="run-list">{timeline.map((ev, idx) => (
          <div key={`${ev.kind}-${ev.id}-${idx}`} className="run-item">
            <div className="run-main"><b>{ev.title}</b><small>{ev.detail}</small></div>
            <div className="workspace-actions"><Badge className={ev.kind === 'change' ? 'status-warning' : 'status-muted'}>{ev.kind}</Badge><small className="muted">{ev.timestamp ? new Date(ev.timestamp).toLocaleString() : ''}</small></div>
          </div>
        ))}</div> : <div className="empty-inline">Run collection to capture baseline snapshots and timeline events.</div>}
      </Card>
    </>}

    {activeTab === 'apps' && (
      <Card className="evidence-card">
        <div className="card-heading">
          <div>
            <h2>Apps, Accounts, Games &amp; Breaches</h2>
            <p>Correlated apps, Play Games, breach exposures, and confirmed accounts created under the same email or username</p>
          </div>
          <div className="row-actions">
            {playCatalog?.total_packages ? <Badge className="status-completed">{playCatalog.total_packages.toLocaleString()} Play packages</Badge> : null}
            <Badge>{appMatrix.length} services</Badge>
          </div>
        </div>
        {item.target_type === 'email' && <div className="ai-subgrid" style={{marginBottom: 16}}>
          <section className="ai-subpanel">
            <b>Direct email-source checks ({emailDirectChecks.length})</b>
            <small>These are the endpoints ARGUS actually queried for this run. “No signal” and “inconclusive” are not proof an account does not exist.</small>
            {emailDirectChecks.length > 0 ? <details>
              <summary>Show every direct check · {emailDirectChecks.filter((check) => check.registered === true).length} public matches · {emailDirectChecks.filter((check) => check.registered === false).length} negative responses · {emailDirectChecks.filter((check) => check.registered == null).length} inconclusive/domain signals</summary>
              <div className="run-list">{emailDirectChecks.map((check, index) => <div className="run-item" key={`${check.platform}-${index}`}>
                <div className="run-main"><b>{check.platform}</b><small>{check.account_note || (check.registered === true ? 'Provider returned a public match for this email.' : check.registered === false ? 'This endpoint returned no match; this is not a universal account absence proof.' : 'Endpoint did not confirm account status.')}</small>{check.matched_by && check.matched_by !== 'email' && <small>Signal type: {check.matched_by}</small>}</div>
                <Badge className={check.registered === true ? 'status-completed' : check.registered === false ? 'status-muted' : 'status-warning'}>{check.registered === true ? 'public match' : check.registered === false ? 'no match' : 'inconclusive'}</Badge>
              </div>)}</div>
            </details> : <div className="empty-inline">No direct email checks have completed yet.</div>}
          </section>
          <section className="ai-subpanel">
            <b>Username-handle pivots ({usernameProfileChecks.length} profile checks)</b>
            <small>The email local-part is only a suggested handle. A matching public profile does not prove it belongs to this email owner.</small>
            {usernameProfileChecks.length > 0 ? <details>
              <summary>Show handle scan results · {usernameProfileChecks.filter((check) => check.status === 'found').length} public profiles · {usernameProfileChecks.filter((check) => check.status === 'inconclusive').length} inconclusive</summary>
              <div className="run-list">{usernameProfileChecks.map((check, index) => <div className="run-item" key={`${check.searched_handle}-${check.platform}-${index}`}>
                <div className="run-main"><b>{check.platform}</b><small>Handle candidate: @{check.searched_handle || 'unknown'} · {check.display_name || check.status}</small>{check.status === 'found' && check.url && <a className="mini-link" href={check.url} target="_blank" rel="noreferrer">Open public profile <ExternalLink size={10}/></a>}</div>
                <Badge className={check.status === 'found' ? 'status-completed' : check.status === 'not_found' ? 'status-muted' : 'status-warning'}>{check.status === 'found' ? 'profile found' : check.status === 'not_found' ? 'not found' : 'inconclusive'}</Badge>
              </div>)}</div>
            </details> : <div className="empty-inline">No username-handle scan has completed. Run the email platform and username modules to create a local-part candidate pivot.</div>}
          </section>
          <section className="ai-subpanel">
            <b>Breach exposure reports ({emailBreachItems.length})</b>
            <small>Providers report breach names, dates and data categories. ARGUS never retrieves or displays plaintext, partial, or hashed passwords.</small>
            {emailBreachItems.length > 0 ? <details>
              <summary>Show reported breaches and exposed data classes</summary>
              <div className="run-list">{emailBreachItems.map((breach, index) => <div className="run-item" key={`${breach.name}-${index}`}>
                <div className="run-main"><b>{breach.name}</b><small>{[breach.provider, breach.date, breach.domain].filter(Boolean).join(' · ') || 'Provider-reported exposure'}</small><small>{Array.isArray(breach.data_classes) && breach.data_classes.length ? `Reported classes: ${breach.data_classes.join(', ')}` : 'No detailed field list supplied by provider.'}</small>{breach.password_data_implicated && <small>Password data implicated: yes. Password contents were not accessed or retained.</small>}{Array.isArray(breach.remediation?.immediate_actions) && breach.remediation.immediate_actions.length > 0 && <small>Recommended: {breach.remediation.immediate_actions.join(' ')}</small>}</div>
                {breach.remediation?.severity && <Badge className="status-warning">{String(breach.remediation.severity).toUpperCase()} risk</Badge>}
              </div>)}</div>
            </details> : <div className="empty-inline">No breach findings in the latest evidence, or the breach collector has not run.</div>}
          </section>
        </div>}
        {appMatrix.length > 0 && (
          <div className="entity-filter-pills">
            <button className={appFilter === 'all' ? 'active' : ''} onClick={() => setAppFilter('all')}>All ({appMatrix.length})</button>
            <button className={appFilter === 'accounts' ? 'active' : ''} onClick={() => setAppFilter('accounts')}>With Account ({appMatrix.filter((r) => r.registered).length})</button>
            <button className={appFilter === 'breached' ? 'active' : ''} onClick={() => setAppFilter('breached')}>Breached ({appMatrix.filter((r) => r.breached).length})</button>
            <button className={appFilter === 'games' ? 'active' : ''} onClick={() => setAppFilter('games')}>Games &amp; Play Games ({appMatrix.filter((r) => r.is_game).length})</button>
            <button className={appFilter === 'developer' ? 'active' : ''} onClick={() => setAppFilter('developer')}>Developer &amp; GitHub ({appMatrix.filter((r) => /github|gitlab|dev|code|npm|pypi|docker|hugging|keybase|openpgp/i.test(`${r.service} ${r.category || ''}`)).length})</button>
          </div>
        )}
        {appMatrix.length > 0 ? (
          <div className="table-wrap"><table><thead><tr><th/><th>APP / GAME</th><th>EMAIL / USERNAME ACCOUNT MATCH</th><th>BREACH EXPOSURE</th><th>EXPOSED DATA</th><th>STORE &amp; GUIDE</th></tr></thead><tbody>
            {appMatrix
              .filter((row) => {
                if (appFilter === 'accounts') return row.registered
                if (appFilter === 'breached') return row.breached
                if (appFilter === 'games') return Boolean(row.is_game)
                if (appFilter === 'developer') return /github|gitlab|dev|code|npm|pypi|docker|hugging|keybase|openpgp/i.test(`${row.service} ${row.category || ''}`)
                return true
              })
              .map((row, idx) => {
              const isOpen = expandedAppRow === idx || row.breaches.length > 0
              const linkedEntity = data.entities.find((e) =>
                (e.type === 'breach' && row.breaches.some((b) => e.value.toLowerCase().includes(b.name.toLowerCase()) || e.label?.toLowerCase() === b.name.toLowerCase())) ||
                (e.type === 'app' && ((row.play_package && String(e.data?.package || '').toLowerCase() === row.play_package.toLowerCase()) || e.label?.toLowerCase() === row.service.toLowerCase())) ||
                (e.type === 'social_profile' && row.profile_urls.includes(e.value))
              )
              return <Fragment key={idx}>
                <tr
                  className="evidence-row-click"
                  onDoubleClick={() => { if (linkedEntity) setGuideEntityId(linkedEntity.id) }}
                  title={linkedEntity ? 'Double-click for How to Find & Verify guide' : 'Click chevron to toggle details'}
                >
                  <td onClick={() => setExpandedAppRow(expandedAppRow === idx ? null : idx)}>
                    {expandedAppRow === idx ? <ChevronDown size={14}/> : <ChevronRight size={14}/>}
                  </td>
                  <td>
                    <div className="app-cell">
                      {row.icon_url ? <img className="app-cell-icon" src={row.icon_url} alt={row.service} referrerPolicy="no-referrer"/> : <div className="app-cell-icon placeholder"><Smartphone size={14}/></div>}
                      <div>
                        <div className="row-actions">
                          <b>{row.service}</b>
                          {row.is_game && <Badge className="status-pending">Game</Badge>}
                          {row.verification === 'unverified' && <Badge className="status-pending" title={row.confidence_basis || 'No corroborated store listing'}>Unverified</Badge>}
                          {typeof row.confidence === 'number' && row.confidence < 0.75 && row.verification !== 'unverified' && (
                            <Badge className="status-pending" title={row.confidence_basis || 'Match confidence'}>Low confidence · {Math.round(row.confidence * 100)}%</Badge>
                          )}
                        </div>
                        <small>{[row.developer, row.category, row.installs ? `${row.installs.toLocaleString()} installs` : ''].filter(Boolean).join(' · ') || 'Platform / Service'}</small>
                        {row.play_package && <code className="mono">{row.play_package}</code>}
                      </div>
                    </div>
                  </td>
                  <td>
                    <div className="row-actions">
                      {row.registered
                        ? <Badge className="status-completed">{row.account_status_label || 'Account Found'}</Badge>
                        : <Badge className="status-muted">{row.account_status_label || 'Not observed'}</Badge>}
                      {row.probability_label && <Badge className={`prob-badge prob-${row.probability_level || 'moderate'}`}>{row.probability_label}</Badge>}
                    </div>
                    {row.emails && row.emails.length > 0 && <small className="mono">Email: {row.emails.join(', ')}</small>}
                    {row.usernames.length > 0 && <small className="mono">User: @{row.usernames.join(', @')}</small>}
                    {row.account_note && <small>{row.account_note}</small>}
                  </td>
                  <td>
                    {row.breached ? <Badge className="status-failed">Breached ({row.breaches.length})</Badge> : <Badge className="status-completed">Clean</Badge>}
                    {row.breaches.length > 0 && <small>{row.breaches.map((b) => b.date ? `${b.name} (${b.date})` : b.name).join(', ')}</small>}
                  </td>
                  <td>{row.data_classes.length > 0 ? <span className="entity-meta-note">{row.data_classes.slice(0, 6).join(', ')}</span> : '—'}</td>
                  <td>
                    <div className="reverse-links">
                      {row.profile_urls.slice(0, 1).map((u) => <a key={u} href={u} target="_blank" rel="noreferrer" className="mini-link">Profile <ExternalLink size={10}/></a>)}
                      {row.store_url && <a href={row.store_url} target="_blank" rel="noreferrer" className="mini-link">App Store <ExternalLink size={10}/></a>}
                      {row.play_url && <a href={row.play_url} target="_blank" rel="noreferrer" className="mini-link">Google Play <ExternalLink size={10}/></a>}
                      {linkedEntity && (
                        <button className="pivot-btn" onClick={() => setGuideEntityId(linkedEntity.id)}><Compass size={10}/> How to find</button>
                      )}
                    </div>
                  </td>
                </tr>
                {isOpen && row.breaches.length > 0 && (
                  <tr className="evidence-detail-row">
                    <td colSpan={6}>
                      <div className="breach-box-stack">
                        {row.breaches.map((b: BreachDetailItem, bIdx: number) => (
                          <div key={`${b.name}-${bIdx}`} className="breach-box">
                            <div className="breach-box-head">
                              <div>
                                <b>{b.name}</b> {b.date && <small className="mono">({b.date})</small>}
                                {b.domain && <small className="muted"> · Domain: {b.domain}</small>}
                              </div>
                              <div className="row-actions">
                                {b.provider && <Badge>{b.provider}</Badge>}
                                {b.remediation?.severity && (
                                  <Badge className={b.remediation.severity === 'critical' || b.remediation.severity === 'high' ? 'status-failed' : 'status-warning'}>
                                    Risk: {b.remediation.severity.toUpperCase()}
                                  </Badge>
                                )}
                              </div>
                            </div>
                            <div className="breach-kv-grid">
                              {b.industry && <div><span>Industry</span><b>{b.industry}</b></div>}
                              {b.xposed_records != null && <div><span>Exposed records</span><b>{Number(b.xposed_records).toLocaleString()}</b></div>}
                              {b.password_data_implicated && <div><span>Password data</span><b>Implicated (contents not accessed)</b></div>}
                              {b.verified !== undefined && b.verified !== null && <div><span>Verified breach</span><b>{String(b.verified)}</b></div>}
                              {b.stealer_family && <div><span>Infostealer family</span><b>{b.stealer_family}</b></div>}
                              {b.data_classes && b.data_classes.length > 0 && <div><span>Data classes</span><b>{b.data_classes.join(', ')}</b></div>}
                            </div>
                            {b.references && b.references.length > 0 && (
                              <p className="breach-ref-line"><small>Public references: {Array.isArray(b.references) ? b.references.join(', ') : String(b.references)}</small></p>
                            )}
                            {b.remediation && (
                              <div className="remediation-block">
                                <div className="remediation-title"><ShieldCheck size={13}/> HOW TO REMOVE &amp; REMEDIATE ({b.remediation.severity.toUpperCase()})</div>
                                {b.remediation.immediate_actions.length > 0 && (
                                  <ul>
                                    {b.remediation.immediate_actions.map((act, aIdx) => <li key={aIdx}>{act}</li>)}
                                  </ul>
                                )}
                                {b.remediation.removal_channels.length > 0 && (
                                  <div className="remediation-channels">
                                    {b.remediation.removal_channels.map((ch, cIdx) => (
                                      <div key={cIdx} className="removal-row">
                                        <div>
                                          <b>{ch.target}</b>
                                          <small>{ch.action}</small>
                                        </div>
                                        {ch.url && (
                                          <a className="mini-link" href={ch.url} target="_blank" rel="noreferrer">
                                            Open channel <ExternalLink size={10}/>
                                          </a>
                                        )}
                                      </div>
                                    ))}
                                  </div>
                                )}
                                {b.remediation.reality_note && <p className="remediation-note">{b.remediation.reality_note}</p>}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            })}
          </tbody></table></div>
        ) : <EmptyState icon={<Smartphone size={20}/>} title="No correlated apps or breaches yet" description="Run collection on an email, username or domain to correlate platforms and breaches."/>}

        <div className="scope-note" style={{marginTop:'16px'}}>
          <span>MOST IMPORTANT APPS, GOOGLE PLAY GAMES &amp; GITHUB REGISTRY ({importantAppsData?.total || 100}+ CURATED PLATFORMS)</span>
          <p>Browse the most important gaming, developer (GitHub, GitLab, NPM, PyPI, HuggingFace), social, and messaging platforms. Build an AI task prompt for any app directly.</p>
          <div className="search-filters-row" style={{marginTop:'8px'}}>
            <Input
              value={importantQuery}
              onChange={(e) => setImportantQuery(e.target.value)}
              placeholder="Filter important apps (e.g. Google Play Games, GitHub, Steam, Discord, Spotify)..."
              style={{flex:1}}
            />
            <select className="input" value={importantCategory} onChange={(e) => setImportantCategory(e.target.value)} style={{maxWidth:'210px'}}>
              <option value="">All categories</option>
              {(importantAppsData?.categories || []).map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <label className="consent-line" style={{fontSize:'11px'}}>
              <input type="checkbox" checked={importantGamesOnly} onChange={(e) => setImportantGamesOnly(e.target.checked)}/>
              <span>Games &amp; Play Games only</span>
            </label>
          </div>
          {importantAppsData?.items && importantAppsData.items.length > 0 && (
            <div className="catalog-grid">
              {importantAppsData.items.map((app) => (
                <div key={app.name} className="catalog-item">
                  <div className="catalog-item-main">
                    <div className="row-actions">
                      <b>{app.name}</b>
                      {app.is_game && <Badge className="status-pending">Game</Badge>}
                    </div>
                    <small>{[app.category, app.developer, app.domain].filter(Boolean).join(' · ')}</small>
                    {app.play_package && <code className="mono">{app.play_package}</code>}
                    <div className="row-actions" style={{marginTop:'4px'}}>
                      {app.supports_email_check && <Badge className="status-completed">Email</Badge>}
                      {app.supports_username_check && <Badge className="status-running">Handle</Badge>}
                      {app.supports_breach_correlation && <Badge>Breach</Badge>}
                    </div>
                  </div>
                  <div className="catalog-item-actions">
                    {app.play_url ? <a className="mini-link" href={app.play_url} target="_blank" rel="noreferrer">Play <ExternalLink size={10}/></a> : <span/>}
                    <button
                      type="button"
                      className="pivot-btn"
                      onClick={() => { setAiTargetApp(app.name); setActiveTab('ai_mode') }}
                    >
                      <Sparkles size={10}/> AI Task Prompt
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="scope-note" style={{marginTop:'16px'}}>
          <span>ALL GOOGLE PLAY STORE APPS ({(playCatalog?.total_packages || playLive?.catalog_size || 0).toLocaleString()} CATALOG + LIVE PLAY STORE SEARCH)</span>
          <p>Search the built-in verified dataset of {playCatalog?.total_packages?.toLocaleString() || '25,000+'} top Google Play apps OR toggle Live Play Store Search to discover any public Android package ID (e.g. <code>com.whatsapp</code>, games, publisher apps) and add it directly.</p>
          <div className="inline-ask-form" style={{marginTop:'8px', flexWrap:'wrap'}}>
            <Search size={14} className="muted-icon"/>
            <input
              className="input"
              value={catalogQuery}
              onChange={(e) => setCatalogQuery(e.target.value)}
              placeholder="Search ALL Play Store apps or package IDs (e.g. com.whatsapp, spotify, supercell)..."
            />
            <button
              type="button"
              className={`pivot-btn ${playLiveMode ? 'active' : ''}`}
              onClick={() => setPlayLiveMode((v) => !v)}
            >
              <Sparkles size={11}/> {playLiveMode ? 'Live Play Store: ON' : 'Search Live Play Store'}
            </button>
            <Link className="mini-link" to="/dorks">GHDB Dorks Workbench <ExternalLink size={10}/></Link>
          </div>
          {!playLiveMode && playCatalog?.items && playCatalog.items.length > 0 && (
            <div className="catalog-grid">
              {playCatalog.items.map((pkg) => (
                <div key={pkg.id} className="catalog-item">
                  <div className="catalog-item-main">
                    <b>{pkg.name}</b>
                    <code className="mono">{pkg.id}</code>
                    <small>{[pkg.category, pkg.developer, pkg.installs ? `${pkg.installs.toLocaleString()} installs` : ''].filter(Boolean).join(' · ')}</small>
                  </div>
                  <div className="catalog-item-actions">
                    <a className="mini-link" href={`https://play.google.com/store/apps/details?id=${encodeURIComponent(pkg.id)}`} target="_blank" rel="noreferrer">Play <ExternalLink size={10}/></a>
                    <button
                      type="button"
                      className="pivot-btn"
                      disabled={importPlayApps.isPending}
                      onClick={() => importPlayApps.mutate(pkg.id)}
                    >
                      <Plus size={10}/> Add &amp; correlate
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
          {playLiveMode && playLive?.items && playLive.items.length > 0 && (
            <div className="catalog-grid">
              {playLive.items.map((pkg) => (
                <div key={pkg.play_package} className="catalog-item">
                  <div className="catalog-item-main">
                    <div className="row-actions">
                      <b>{pkg.name}</b>
                      {pkg.source && <Badge className="status-running">{pkg.source}</Badge>}
                    </div>
                    <code className="mono">{pkg.play_package}</code>
                    <small>{[pkg.category, pkg.developer, pkg.installs ? `${pkg.installs.toLocaleString()} installs` : ''].filter(Boolean).join(' · ')}</small>
                  </div>
                  <div className="catalog-item-actions">
                    <a className="mini-link" href={pkg.play_url || `https://play.google.com/store/apps/details?id=${encodeURIComponent(pkg.play_package)}`} target="_blank" rel="noreferrer">Play <ExternalLink size={10}/></a>
                    <button
                      type="button"
                      className="pivot-btn"
                      disabled={importPlayApps.isPending}
                      onClick={() => importPlayApps.mutate(pkg.play_package)}
                    >
                      <Plus size={10}/> Add &amp; correlate
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="scope-note">
          <span>GOOGLE PLAY STORE &amp; TAKEOUT LIBRARY IMPORT</span>
          <p>Import your own Google Takeout Play Store JSON (<code>Library.json</code> / <code>Installs.json</code>) or paste package IDs / app names below to correlate with breaches.</p>
          <div className="play-import-box">
            <textarea className="input textarea" rows={2} value={playAppsInput} onChange={(e) => setPlayAppsInput(e.target.value)} placeholder="Paste Google Takeout JSON or app names/package IDs (one per line)..."/>
            <div className="play-import-actions">
              <label className="pivot-btn">Upload JSON/TXT<input type="file" accept=".json,.txt" hidden onChange={async (e) => { const f = e.target.files?.[0]; if (f) setPlayAppsInput(await f.text()) }}/></label>
              <Button size="sm" disabled={!playAppsInput.trim() || importPlayApps.isPending} onClick={() => importPlayApps.mutate(playAppsInput)}>{importPlayApps.isPending ? 'Correlating...' : 'Import & correlate'}</Button>
            </div>
            {importPlayApps.error && <div className="error-message">{importPlayApps.error.message}</div>}
          </div>
        </div>
      </Card>
    )}

    {activeTab === 'pictures' && (
      <div className="page-stack">
        <PalantirImageGeoPanel
          investigationId={id}
          imageEntities={data.entities.filter((e) => e.type === 'image').map((e) => ({ id: e.id, label: e.label || e.value, value: e.value }))}
        />
        <Card className="evidence-card">
          <div className="card-heading"><div><h2>Pictures &amp; internet images gallery</h2><p>Avatars, app icons, banners, website images and uploaded photos with EXIF &amp; perceptual hash pivots</p></div><Badge>{galleryImages.length} pictures</Badge></div>
          {galleryImages.length > 0 ? <div className="picture-gallery">{galleryImages.map((pic, idx) => (
            <div className="picture-card" key={idx}>
              <div className="picture-frame"><AuthenticatedImage source={pic.src} alt={pic.title} referrerPolicy="no-referrer"/></div>
              <div className="picture-meta"><b>{pic.title}</b><small>{pic.subtitle}</small><div className="picture-actions">{pic.entity.type === 'image' && pic.entity.value !== item.target && <button className="pivot-btn" onClick={() => navigate(`/investigations?new=1&targetType=image&target=${encodeURIComponent(pic.entity.value)}&title=${encodeURIComponent(`Image EXIF: ${pic.title}`)}`)}><SearchCheck size={11}/> Inspect EXIF</button>}{!pic.src.startsWith('upload://') && <a className="mini-link" href={pic.src} target="_blank" rel="noreferrer">Open <ExternalLink size={10}/></a>}</div></div>
            </div>
          ))}</div> : <EmptyState icon={<ImageIcon size={20}/>} title="No pictures collected yet" description="Run collection to populate the pictures gallery."/>}
        </Card>
      </div>
    )}

    {activeTab === 'entities' && <>
      <Card className="wide-card">
        <div className="card-heading"><div><h2>Discovered entities</h2><p>Normalized findings across OSINT collectors — <b>tap or double-click any finding</b> to inspect how to find &amp; verify it, source, verification and limitations</p></div><Link className="text-link" to={`/investigations/${id}/graph`}>Open graph <GitFork size={14}/></Link></div>
        <div className="list-toolbar" style={{marginBottom: 10}}>
          <div className="search-input">
            <Search size={14}/>
            <Input value={entityQuery} onChange={(e) => setEntityQuery(e.target.value)} placeholder="Search entities or relationships..." aria-label="Search entities or relationships"/>
          </div>
        </div>
        {entityTypes.length > 1 && <div className="entity-filter-pills"><button className={entityFilter === 'all' ? 'active' : ''} onClick={() => setEntityFilter('all')}>All ({data.entities.length})</button>{entityTypes.map((type) => <button key={type} className={entityFilter === type ? 'active' : ''} onClick={() => setEntityFilter(type)}>{type.replace('_', ' ')} ({data.entities.filter((e) => e.type === type).length})</button>)}</div>}
        {visibleEntities.length ? <div className="entity-table">{visibleEntities.map((entity) => {
          const pivot = pivotParamsFor(entity)
          const isSelf = pivot && pivot.targetType === item.target_type && pivot.target.toLowerCase() === item.target.toLowerCase()
          return <div
            className="entity-row"
            key={entity.id}
            onDoubleClick={() => setGuideEntityId(entity.id)}
            title="Double-click finding to open How to Find & Verify guide"
          >
            <div className={`entity-type-icon type-${entity.type}`}>{entityIcon(entity.type)}</div>
            <div className="entity-data"><b>{entity.label || entity.value}</b><span className="mono">{entity.value}</span><EntityExtras entity={entity}/></div>
            <Badge>{entity.type.replace('_', ' ')}</Badge>
            {entity.probability_label && (
              <Badge className={`prob-badge prob-${entity.probability_level || 'moderate'}`}>
                {entity.probability_label}
              </Badge>
            )}
            <div className="confidence"><div><span style={{width: `${Math.round(entity.confidence * 100)}%`}}/></div><small>{Math.round(entity.confidence * 100)}%</small></div>
            <button className="pivot-btn" title="Open How to Find & Verify guide" onClick={() => setGuideEntityId(entity.id)}><Compass size={12}/> How to find</button>
            {pivot && !isSelf && <button className="pivot-btn" title={`Pivot: investigate ${pivot.target}`} onClick={() => navigate(`/investigations?new=1&targetType=${encodeURIComponent(pivot.targetType)}&target=${encodeURIComponent(pivot.target)}&title=${encodeURIComponent(pivot.title)}`)}><SearchCheck size={12}/> Pivot</button>}
          </div>
        })}</div> : <EmptyState icon={<Target size={20}/>} title="No entities discovered" description="Start collection to discover public entities."/>}
      </Card>
      {visibleRelationships.length > 0 && <Card className="evidence-card"><div className="card-heading"><div><h2>Entity connections</h2><p>Source observations and analyst interpretations</p></div><Badge>{visibleRelationships.length} links</Badge></div><div className="rel-list">{visibleRelationships.map((rel) => <div className="rel-row" key={rel.id}><div className="rel-chain"><code className="rel-node">{rel.source}</code><span className="rel-type">{rel.type.replace(/_/g, ' ')}</span><code className="rel-node">{rel.target}</code>{rel.probability_label && <Badge className={`prob-badge prob-${rel.probability_level || 'moderate'}`}>{rel.probability_label}</Badge>}</div><small className="rel-exp">{rel.explanation}</small></div>)}</div></Card>}
    </>}

    {activeTab === 'evidence' && <>
      <div className="content-grid workspace-grid">
        <Card className="evidence-card">
          <div className="card-heading"><div><h2>Evidence ledger</h2><p>Click any observation row to inspect provenance, source reliability, freshness, and SHA-256 hash</p></div><Badge>{data.evidence.length} records</Badge></div>
          {data.evidence.length ? <>
            <div className="table-wrap desktop-evidence-table"><table><thead><tr><th/><th>MODULE / SOURCE</th><th>RELIABILITY</th><th>FRESHNESS</th><th>CONF</th><th>COLLECTED</th></tr></thead><tbody>
              {data.evidence.map((ev) => {
                const open = expandedEvidence === ev.id
                return <Fragment key={ev.id}>
                  <tr className="evidence-row-click" onClick={() => setExpandedEvidence(open ? null : ev.id)}>
                    <td>{open ? <ChevronDown size={14}/> : <ChevronRight size={14}/>}</td>
                    <td><b>{ev.module_id}</b><small>{ev.source_name} · v{ev.version || 1}</small></td>
                    <td className="numeric">{Math.round((ev.source_reliability ?? ev.confidence) * 100)}%</td>
                    <td><Badge className={ev.freshness_status === 'fresh' ? 'status-completed' : 'status-warning'}>{ev.freshness_status || 'fresh'}</Badge></td>
                    <td className="numeric">{Math.round(ev.confidence * 100)}/100</td>
                    <td className="muted">{ev.collected_at ? new Date(ev.collected_at).toLocaleString() : '—'}</td>
                  </tr>
                  {open && <tr className="evidence-detail-row"><td colSpan={6}><div className="evidence-json-wrap"><div className="evidence-hash-line">SHA-256: <code>{ev.evidence_hash}</code> · Verification: <code>{ev.verification_status}</code></div><pre>{JSON.stringify(ev.data, null, 2)}</pre></div></td></tr>}
                </Fragment>
              })}
            </tbody></table></div>
            <div className="mobile-evidence-cards">
              {data.evidence.map((ev) => {
                const open = expandedEvidence === ev.id
                return <div className="mobile-evidence-card" key={`m-${ev.id}`}>
                  <button type="button" className="mobile-evidence-head" onClick={() => setExpandedEvidence(open ? null : ev.id)}>
                    <div>
                      <b>{ev.module_id}</b>
                      <small>{ev.source_name} · Score {Math.round(ev.confidence * 100)}/100 · {ev.verification_status}</small>
                    </div>
                    <div className="row-actions">
                      <Badge className={ev.freshness_status === 'fresh' ? 'status-completed' : 'status-warning'}>{ev.freshness_status || 'fresh'}</Badge>
                      {open ? <ChevronDown size={15}/> : <ChevronRight size={15}/>}
                    </div>
                  </button>
                  {open && <div className="evidence-json-wrap">
                    <div className="evidence-hash-line">SHA-256: <code>{ev.evidence_hash}</code> · Reliability: {Math.round((ev.source_reliability ?? ev.confidence) * 100)}%</div>
                    {ev.source_url && <a href={ev.source_url} target="_blank" rel="noreferrer" className="mini-link" style={{marginBottom: 6, display: 'inline-flex'}}>Source link <ExternalLink size={11}/></a>}
                    <pre>{JSON.stringify(ev.data, null, 2)}</pre>
                  </div>}
                </div>
              })}
            </div>
          </> : <div className="empty-inline">Evidence appears here after collection.</div>}
        </Card>

        <div className="right-stack">
          <Card>
            <div className="card-heading"><div><h2>{localAndroid ? 'Local run history' : `Adaptive planner queue (${tasks.length})`}</h2><p>{localAndroid ? 'Recorded results from the embedded worker' : 'Prioritized durable task queue & per-module launcher'}</p></div><Activity size={17} className="muted-icon"/></div>
            {!localAndroid && (modulesCatalog?.modules || []).filter((m) => m.supported_types.includes(item.target_type)).length > 0 && (
              <div className="module-runner-pills">
                {(modulesCatalog?.modules || []).filter((m) => m.supported_types.includes(item.target_type)).map((m) => (
                  <button key={m.id} className="pivot-btn" disabled={!canRunInvestigation || running || runModule.isPending} title={`Run ${m.name}`} onClick={() => runModule.mutate(m.id)}><Play size={10}/> {m.id}</button>
                ))}
              </div>
            )}
            {tasks.length ? <div className="run-list">{tasks.slice(0, 15).map((t) => (
              <div className="run-item" key={t.id}>
                <div className="run-main"><b>{t.module_id}</b><small>Hop {t.hop_depth} · Prio {t.priority} · {t.target_value}</small>{t.reason && <small>{t.reason}</small>}{t.error_message && <small className="run-error">{t.error_message}</small>}</div>
                <Badge className={statusClass[t.status] || ''}>{t.status}</Badge>
              </div>
            ))}</div> : (data.module_runs.length ? <div className="run-list">{data.module_runs.map((mrun) => <div className="run-item" key={mrun.id}><div className="run-main"><b>{mrun.module_id}</b><small>{mrun.found_count} records</small></div><Badge className={statusClass[mrun.status] || ''}>{mrun.status}</Badge></div>)}</div> : <div className="empty-inline">{localAndroid ? 'No local run recorded yet.' : 'No tasks queued yet.'}</div>)}
          </Card>

          <Card>
            <div className="card-heading"><div><h2>15-section report exports</h2><p>Portable reports with optional PII redaction</p></div><FileText size={17} className="muted-icon"/></div>
            <label className="consent-line" style={{marginBottom:'10px'}}><input type="checkbox" checked={redactExport} onChange={(e) => setRedactExport(e.target.checked)}/><span>Redact emails, phone numbers & wallet addresses</span></label>
            <div className="export-grid">
              {(['pdf', 'md', 'html', 'csv', 'json'] as const).map((format) => (
                <button key={format} onClick={() => downloadReport(id, format, redactExport).catch((e) => alert(e.message))}><Download size={14}/><span>{format.toUpperCase()}</span></button>
              ))}
            </div>
            <Link to={`/investigations/${id}/graph`} className="secondary-action">View Knowledge Graph 2.0 <ArrowUpRight size={14}/></Link>
          </Card>
        </div>
      </div>
    </>}
    {guideEntityId !== null && (
      <FindingGuideModal
        investigationId={id}
        entityId={guideEntityId}
        onClose={() => setGuideEntityId(null)}
      />
    )}
  </div>
}

function GoogleOwnerPanel({ investigationId, target, evidence, onCollected }: { investigationId: number; target: string; evidence: InvestigationDetail['evidence']; onCollected: () => void }) {
  const [confirmOwner, setConfirmOwner] = useState(false)
  const [includeCalendar, setIncludeCalendar] = useState(false)
  const [includePlayGames, setIncludePlayGames] = useState(false)
  const [requestCalendarScope, setRequestCalendarScope] = useState(false)
  const [requestPlayGamesScope, setRequestPlayGamesScope] = useState(false)
  const [requestWorkspaceAdminScope, setRequestWorkspaceAdminScope] = useState(false)
  const [includeWorkspaceCustomer, setIncludeWorkspaceCustomer] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const queryClient = useQueryClient()
  const { data, refetch } = useQuery({
    queryKey: ['google-owner-oauth-status'],
    queryFn: () => api<any>('/api/v1/google/oauth/status'),
  })
  const start = useMutation({
    mutationFn: async () => api<{ authorization_url: string }>('/api/v1/google/oauth/start', {
      method: 'POST',
      body: JSON.stringify({
        request_calendar_scope: requestCalendarScope,
        request_play_games_scope: requestPlayGamesScope,
        request_workspace_admin_scope: requestWorkspaceAdminScope,
      }),
    }),
    onSuccess: ({ authorization_url }) => {
      if (isTauriRuntime() || isCapacitorNative()) {
        void openExternalUrl(authorization_url)
      } else {
        const popup = window.open(authorization_url, 'argus-google-oauth', 'popup,width=560,height=720')
        if (!popup) void openExternalUrl(authorization_url)
      }
      setMessage('Complete Google consent in the opened window, then refresh connection status here.')
      setError('')
    },
    onError: (reason: Error) => setError(reason.message),
  })
  const collect = useMutation({
    mutationFn: () => api<any>('/api/v1/google/oauth/collect', {
      method: 'POST',
      body: JSON.stringify({
        investigation_id: investigationId,
        confirm_owner_authorized: confirmOwner,
        include_primary_calendar_events: includeCalendar,
        include_play_games_profile: includePlayGames,
        include_workspace_customer_data: includeWorkspaceCustomer,
        max_events: 50,
      }),
    }),
    onSuccess: async (result) => {
      setMessage(`Owner-authorized Google evidence collected (${result.evidence_added} evidence records, ${result.entities_added} entities). ${result.warnings?.join(' ') || ''}`)
      setError('')
      onCollected()
      await queryClient.invalidateQueries({ queryKey: ['investigation', investigationId] })
    },
    onError: (reason: Error) => { setError(reason.message); setMessage('') },
  })
  const disconnect = useMutation({
    mutationFn: () => api('/api/v1/google/oauth/connection', { method: 'DELETE' }),
    onSuccess: async () => {
      setMessage('Google account disconnected and local tokens deleted.')
      setError('')
      await refetch()
      await queryClient.invalidateQueries({ queryKey: ['google-owner-oauth-status'] })
    },
    onError: (reason: Error) => setError(reason.message),
  })
  const latestGoogleEvidence = [...evidence].reverse().find((record) => record.module_id === 'google.owner_oauth')
  const hasCalendarScope = Boolean(data?.granted_scopes?.includes('https://www.googleapis.com/auth/calendar.readonly'))
  const hasPlayGamesScope = Boolean(data?.granted_scopes?.includes('https://www.googleapis.com/auth/games'))
  const hasWorkspaceAdminScope = Boolean(data?.granted_scopes?.includes('https://www.googleapis.com/auth/admin.directory.customer.readonly'))
  const statuses = [
    ['Email → GAIA ID', 'Not resolved: Google OIDC subject is not asserted to be GAIA.'],
    ['Profile photo', 'Owner profile photo URL available; custom/default flag, cover photo and last edit time unavailable via this API.'],
    ['Account user types', 'Not exposed by Google OIDC userinfo.'],
    ['Workspace / Chat customer context', 'Optional Admin SDK `my_customer` lookup returns Workspace customer ID/domain/creation time only for a consenting Workspace admin. It does not expose Chat-specific entity type, users, or messages.'],
    ['Google+', 'Unavailable: discontinued service.'],
    ['Play Games', 'Owner-only: documented players.get(me) returns player ID, display name, avatar/banner, profile visibility and available experience fields with a separate games-scope grant. It does not return other accounts or global played-games history.'],
    ['Maps reviews', 'No arbitrary profile lookup; requires a directly verified public contributor reference.'],
    ['Calendar / events', 'Public email-to-ICS checks are separate and report feed metadata/event count. Optional owner OAuth reads only the primary calendar after explicit confirmation (max 100 events).'],
    ['JSON export', 'Included in the investigation JSON report and portability export.'],
  ]
  return <Card>
    <div className="card-heading"><div><h2><CalendarDays size={16}/> Google owner-authorized data</h2><p>Only the matching Google account owner can connect. No private third-party account lookups.</p></div><Badge className={data?.connected ? 'status-completed' : data?.configured ? 'status-muted' : 'status-warning'}>{!data?.configured ? 'OAuth not configured' : data.connected ? `Connected · ${data.account_email}` : 'Not connected'}</Badge></div>
    {!data?.configured && <p className="muted">Configure GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET, an allowlisted callback URI, and GOOGLE_OAUTH_TOKEN_ENCRYPTION_KEY on the backend.</p>}
    <div className="stack-sm" style={{margin: '10px 0'}}>
      <p className="muted">Optional Google permissions requested only when you select them before connecting or reconnecting:</p>
      <label className="consent-line"><input type="checkbox" checked={requestPlayGamesScope} onChange={(event) => setRequestPlayGamesScope(event.target.checked)}/><span>Google Play Games profile scope — owner’s player ID, display name, avatar/banner, profile visibility and available experience information.</span></label>
      <label className="consent-line"><input type="checkbox" checked={requestCalendarScope} onChange={(event) => setRequestCalendarScope(event.target.checked)}/><span>Google Calendar read-only scope — owner’s primary calendar events.</span></label>
      <label className="consent-line"><input type="checkbox" checked={requestWorkspaceAdminScope} onChange={(event) => setRequestWorkspaceAdminScope(event.target.checked)}/><span>Workspace Admin SDK customer read-only scope — requires a Workspace administrator; returns customer ID/domain/creation time, not Chat messages or users.</span></label>
    </div>
    {data?.connected && data.account_email?.toLowerCase() !== target.toLowerCase() && <div className="error-message">Connected owner {data.account_email} does not match this investigation email ({target}). Collection is blocked.</div>}
    <div className="row-actions">
      <Button variant="secondary" onClick={() => start.mutate()} disabled={!data?.configured || start.isPending}><Plug size={14}/>{data?.connected ? 'Reconnect Google account' : 'Connect Google account'}</Button>
      <Button variant="secondary" onClick={() => { refetch(); setMessage('Connection status refreshed.') }}>Refresh status</Button>
      {data?.connected && <Button variant="danger" onClick={() => disconnect.mutate()} disabled={disconnect.isPending}><X size={14}/>Disconnect</Button>}
    </div>
    {data?.connected && data.account_email?.toLowerCase() === target.toLowerCase() && <div className="stack-sm" style={{marginTop: 12}}>
      <label className="consent-line"><input type="checkbox" checked={confirmOwner} onChange={(event) => setConfirmOwner(event.target.checked)}/><span>I am authorized to collect data from this connected account owner, and this investigation was created with authorization confirmed.</span></label>
      <label className="consent-line"><input type="checkbox" checked={includePlayGames} disabled={!hasPlayGamesScope} onChange={(event) => setIncludePlayGames(event.target.checked)}/><span>{hasPlayGamesScope ? 'Read the connected owner’s Play Games profile (player ID, display name, avatar/banner and available experience fields).' : 'Play Games profile scope not granted; select the Play Games permission above and reconnect first.'}</span></label>
      <label className="consent-line"><input type="checkbox" checked={includeCalendar} disabled={!hasCalendarScope} onChange={(event) => setIncludeCalendar(event.target.checked)}/><span>{hasCalendarScope ? 'Also read up to 50 events from the connected owner’s primary Google Calendar (sensitive personal data).' : 'Calendar read scope not granted; select the Calendar permission above and reconnect first.'}</span></label>
      <label className="consent-line"><input type="checkbox" checked={includeWorkspaceCustomer} disabled={!hasWorkspaceAdminScope} onChange={(event) => setIncludeWorkspaceCustomer(event.target.checked)}/><span>{hasWorkspaceAdminScope ? 'Read this Workspace customer record (administrator account required).' : 'Workspace Admin SDK scope not granted; select the admin permission above and reconnect first.'}</span></label>
      <Button onClick={() => collect.mutate()} disabled={!confirmOwner || collect.isPending}><ShieldCheck size={14}/>{collect.isPending ? 'Collecting…' : 'Collect consented Google data'}</Button>
    </div>}
    {message && <p className="muted" role="status">{message}</p>}{error && <div className="error-message" role="alert">{error}</div>}
    {latestGoogleEvidence && <details className="ai-subpanel" style={{marginTop: 14}}><summary><b>Latest Google owner collection result</b> · {latestGoogleEvidence.collected_at}</summary><pre className="ai-summary-body">{JSON.stringify(latestGoogleEvidence.data, null, 2)}</pre></details>}
    <div className="ai-subpanel" style={{marginTop: 14}}><b>Requested field availability</b><div className="run-list">{statuses.map(([name, status]) => <div className="run-item" key={name}><div className="run-main"><b>{name}</b><small>{status}</small></div></div>)}</div></div>
  </Card>
}

function Metric({label, value}: {label: string; value: string | number}) {
  return <Card className="mini-stat"><span>{label}</span><b>{value}</b></Card>
}
