import { useNarrowLayout } from '../lib/useNarrowLayout'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Background, Controls, Edge, Handle, MarkerType, MiniMap, Node, NodeProps, Position,
  ReactFlow, ReactFlowProvider, useEdgesState, useNodesState, useReactFlow,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, AtSign, Building2, Coins, Compass, Cpu, Crosshair, Download, ExternalLink, FileText, Focus,
  GitFork, Globe2, GripVertical, Image as ImageIcon, Info, KeyRound, Lock, Mail, Map as MapIcon, MapPin,
  Maximize2, Network, Phone, Plug, RotateCcw, Route, Search, SearchCheck, ShieldAlert, Smartphone, Sparkles,
  Target, Unlock, User, ZoomIn, ZoomOut,
} from 'lucide-react'
import { api, Investigation } from '../lib/api'
import { AuthenticatedImage } from '../components/AuthenticatedImage'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/EmptyState'
import { FindingGuideModal } from '../components/FindingGuideModal'

const nodeAccent: Record<string, string> = {
  domain: '#6c98d5', ip: '#55c7a6', subdomain: '#ae91ec', nameserver: '#e0ad63',
  technology: '#df8298', network: '#6bbedb', email: '#60a5fa', username: '#c084fc',
  social_profile: '#38bdf8', image: '#f472b6', location: '#34d399', port: '#fbbf24', gaia: '#60a5fa',
  breach: '#fb7185', vulnerability: '#f87171', threat_indicator: '#ef4444', phone: '#22d3ee',
  crypto: '#facc15', app: '#fb923c', asn: '#6bbedb', organization: '#a3e635',
  device: '#f59e0b', person: '#2dd4bf', pgp_key: '#e0ad63', cert: '#a78bfa',
  hash: '#f97316', url: '#38bdf8', document: '#38bdf8', evidence: '#94a3b8', cross_investigation: '#f59e0b',
}

function nodeIcon(type: string) {
  switch (type) {
    case 'ip': case 'network': case 'asn': return <Network size={13}/>
    case 'email': return <Mail size={13}/>
    case 'username': case 'social_profile': return <AtSign size={13}/>
    case 'image': return <ImageIcon size={13}/>
    case 'app': return <Smartphone size={13}/>
    case 'location': return <MapPin size={13}/>
    case 'port': return <Plug size={13}/>
    case 'breach': case 'vulnerability': case 'threat_indicator': case 'hash': return <ShieldAlert size={13}/>
    case 'phone': return <Phone size={13}/>
    case 'crypto': return <Coins size={13}/>
    case 'organization': return <Building2 size={13}/>
    case 'device': case 'technology': return <Cpu size={13}/>
    case 'person': return <User size={13}/>
    case 'pgp_key': case 'cert': return <KeyRound size={13}/>
    case 'evidence': case 'document': return <FileText size={13}/>
    case 'cross_investigation': return <Sparkles size={13}/>
    case 'domain': case 'subdomain': case 'url': return <Globe2 size={13}/>
    default: return <Target size={13}/>
  }
}

function EntityGraphNode({ data, selected }: NodeProps) {
  const d = data as any
  const entityType = String(d.entityType || 'default')
  const accent = nodeAccent[entityType] || '#4c73a8'
  const meta = d.meta || {}
  const rawImg = entityType === 'image'
    ? String(d.value || '')
    : (typeof meta.avatar_url === 'string' && meta.avatar_url.startsWith('http')
      ? meta.avatar_url
      : (typeof meta.icon_url === 'string' && meta.icon_url.startsWith('http') ? meta.icon_url : ''))
  const isCross = entityType === 'cross_investigation'
  const highlighted = Boolean(d.pathHighlighted)
  const dimmed = Boolean(d.dimmed)
  const probLevel = String(d.probabilityLevel || '')

  return (
    <div
      title="Drag to arrange · Tap/click to inspect · Double-click for verification guide"
      className={`custom-graph-node ${selected ? 'selected' : ''} ${isCross ? 'cross-node' : ''} ${highlighted ? 'path-highlight' : ''} ${dimmed ? 'dimmed-node' : ''}`}
      style={{
        borderColor: selected || highlighted ? (highlighted ? '#f59e0b' : accent) : `${accent}bb`,
        boxShadow: selected || highlighted
          ? `0 0 0 2.5px ${highlighted ? '#f59e0b' : accent}, 0 18px 38px rgba(0, 0, 0, 0.55)`
          : '0 10px 26px rgba(0, 0, 0, 0.36)',
      }}
    >
      <Handle type="target" position={Position.Top} style={{ background: accent, width: 9, height: 9, border: '1.5px solid #0b1321' }}/>
      <div className="cgn-head">
        <span className="cgn-type" style={{ color: accent }}>
          {nodeIcon(entityType)} {entityType.replace(/_/g, ' ')}
        </span>
        <span className="cgn-head-right">
          <span className={`cgn-conf ${probLevel ? `prob-${probLevel}` : ''}`}>
            {d.cross_match ? "Candidate" : Math.round(Number(d.confidence || 0) * 100) + "%"}
          </span>
          <GripVertical size={12} className="cgn-grip" aria-hidden="true"/>
        </span>
      </div>
      <div className="cgn-body">
        {rawImg && <AuthenticatedImage className="cgn-thumb" source={rawImg} alt={d.label} referrerPolicy="no-referrer"/>}
        <div className="cgn-text">
          <b>{d.label}</b>
          <small className="mono">{d.value}</small>
        </div>
      </div>
      <Handle type="source" position={Position.Bottom} style={{ background: accent, width: 9, height: 9, border: '1.5px solid #0b1321' }}/>
    </div>
  )
}

const nodeTypes = { entity: EntityGraphNode }

function clusterAngle(entityType: string): number {
  if (['ip', 'network', 'asn', 'port', 'domain', 'subdomain', 'nameserver', 'cert', 'url'].includes(entityType)) return -Math.PI * 0.75
  if (['social_profile', 'username', 'person', 'email', 'organization', 'phone', 'app'].includes(entityType)) return -Math.PI * 0.25
  if (['image', 'device', 'location', 'evidence', 'document'].includes(entityType)) return Math.PI * 0.75
  if (['breach', 'vulnerability', 'threat_indicator', 'technology', 'pgp_key', 'crypto', 'hash'].includes(entityType)) return Math.PI * 0.25
  return 0
}

function downloadSvgDrawing(nodes: Node[], edges: Edge[], title: string) {
  if (!nodes.length) return
  const pad = 160
  const xs = nodes.map((n) => n.position.x)
  const ys = nodes.map((n) => n.position.y)
  const minX = Math.min(...xs) - pad
  const minY = Math.min(...ys) - pad
  const maxX = Math.max(...xs) + 250 + pad
  const maxY = Math.max(...ys) + 110 + pad
  const width = Math.max(900, maxX - minX)
  const height = Math.max(600, maxY - minY)
  const posById = new Map(nodes.map((n) => [n.id, n.position]))
  const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

  const edgeSvg = edges.map((e) => {
    const s = posById.get(e.source)
    const t = posById.get(e.target)
    if (!s || !t) return ''
    const x1 = s.x - minX + 118
    const y1 = s.y - minY + 42
    const x2 = t.x - minX + 118
    const y2 = t.y - minY + 42
    const dash = (e.data as any)?.cross_match ? 'stroke-dasharray="6 4"' : ''
    return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#FFAA32" stroke-opacity="0.55" stroke-width="1.5" ${dash}/><text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 4}" fill="#A6A3AA" font-size="9" font-family="monospace" text-anchor="middle">${esc(String(e.label || ''))}</text>`
  }).join('\n')

  const nodeSvg = nodes.map((n) => {
    const d = n.data as any
    const x = n.position.x - minX
    const y = n.position.y - minY
    const accent = nodeAccent[String(d.entityType || '')] || '#FFAA32'
    return `<g transform="translate(${x},${y})"><rect width="236" height="82" rx="10" fill="#11131A" stroke="${accent}" stroke-width="1.8"/><text x="10" y="18" fill="${accent}" font-size="9" font-family="monospace">${esc(String(d.entityType || '').toUpperCase())}</text><text x="10" y="38" fill="#F5F2F1" font-size="11" font-weight="bold" font-family="sans-serif">${esc(String(d.label || '').slice(0, 28))}</text><text x="10" y="56" fill="#A6A3AA" font-size="9" font-family="monospace">${esc(String(d.value || '').slice(0, 32))}</text></g>`
  }).join('\n')

  const svg = `<?xml version="1.0" encoding="UTF-8"?><svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><rect width="100%" height="100%" fill="#07080C"/><text x="24" y="34" fill="#FFD15C" font-size="16" font-weight="bold" font-family="sans-serif">ARGUS Knowledge Graph — ${esc(title)}</text>${edgeSvg}${nodeSvg}</svg>`
  const blob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'argus-knowledge-graph.svg'
  link.click()
  URL.revokeObjectURL(url)
}

type GraphLayout = 'constellation' | 'hierarchical' | 'radial' | 'grid'
type Positions = Record<string, { x: number; y: number }>

function readGraphPositions(key: string): Positions {
  if (!key) return {}
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) || '{}')
    if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return {}
    return Object.fromEntries(Object.entries(saved).filter(([id, point]) =>
      id !== '__proto__' && point && Number.isFinite(point.x) && Number.isFinite(point.y),
    ))
  } catch {
    return {}
  }
}

function GraphCanvasInner() {
  const narrow = useNarrowLayout()
  const routeParams = useParams()
  const navigate = useNavigate()
  const rf = useReactFlow()
  const [selectedId, setSelectedId] = useState(routeParams.id || '')
  const [graphMode, setGraphMode] = useState<'standard' | 'clusters' | 'infrastructure' | 'identity' | 'evidence'>('standard')
  const [layoutMode, setLayoutMode] = useState<GraphLayout>('constellation')
  const [minConfidence, setMinConfidence] = useState(0)
  const [nodeQuery, setNodeQuery] = useState('')
  const [typeFilter, setTypeFilter] = useState('all')
  const [focusNeighbors, setFocusNeighbors] = useState(false)
  const [dragLocked, setDragLocked] = useState(() => (typeof window !== 'undefined' && window.innerWidth <= 760))
  const [viewMode, setViewMode] = useState<'canvas' | 'list'>('canvas')
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(() => (typeof window === 'undefined' || window.innerWidth > 760))
  const [showMinimap, setShowMinimap] = useState(() => (typeof window === 'undefined' || window.innerWidth > 760))
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
  const [selectedEdge, setSelectedEdge] = useState<any>(null)
  const [guideEntityId, setGuideEntityId] = useState<number | null>(null)
  const [pathSource, setPathSource] = useState('')
  const [pathTarget, setPathTarget] = useState('')
  const [layoutVersion, setLayoutVersion] = useState(0)
  const [relationshipView, setRelationshipView] = useState<'compact' | 'groups' | 'all'>('compact')
  const [relationshipTypes, setRelationshipTypes] = useState<string[]>([])
  const [relationshipFamilies, setRelationshipFamilies] = useState<string[]>([])
  const [focusEntityId, setFocusEntityId] = useState('')
  const [neighborDepth, setNeighborDepth] = useState(1)
  const [focusDirection, setFocusDirection] = useState<'both' | 'incoming' | 'outgoing'>('both')
  const [graphOffset, setGraphOffset] = useState(0)
  const [directedPath, setDirectedPath] = useState(false)
  const [revealedMemberIds, setRevealedMemberIds] = useState<string[]>([])

  const draggedPositionsRef = useRef<Positions>({})
  const history = useRef<{ undo: Positions[]; redo: Positions[] }>({ undo: [], redo: [] })
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])

  const { data: list } = useQuery({ queryKey: ['investigations'], queryFn: () => api<{items: Investigation[]}>('/api/v1/investigations') })
  const investigationId = selectedId || String(list?.items?.[0]?.id || '')
  const graphParams = new URLSearchParams({ mode: graphMode, min_confidence: String(minConfidence), limit: '250', offset: String(graphOffset) })
  if (relationshipTypes.length) graphParams.set('relationship_type', relationshipTypes.join(','))
  if (relationshipFamilies.length) graphParams.set('relationship_family', relationshipFamilies.join(','))
  if (focusEntityId) {
    graphParams.set('focus_entity_id', focusEntityId)
    graphParams.set('neighbor_depth', String(neighborDepth))
    graphParams.set('focus_direction', focusDirection)
  }
  const { data: graph } = useQuery({
    queryKey: ['graph', investigationId, graphMode, minConfidence, relationshipTypes, relationshipFamilies, focusEntityId, neighborDepth, focusDirection, graphOffset],
    queryFn: () => api<any>(`/api/v1/investigations/${investigationId}/graph?${graphParams.toString()}`),
    enabled: !!investigationId,
  })
  const { data: detail } = useQuery({ queryKey: ['investigation', investigationId], queryFn: () => api<any>(`/api/v1/investigations/${investigationId}`), enabled: !!investigationId })

  const caseKey = detail?.investigation?.public_id
  const layoutKey = caseKey ? `argus-graph-layout:${caseKey}:${layoutMode}` : ''

  useEffect(() => {
    draggedPositionsRef.current = readGraphPositions(layoutKey)
    history.current = { undo: [], redo: [] }
    setLayoutVersion(version => version + 1)
  }, [layoutKey])

  useEffect(() => {
    setSelectedEdge(null)
    setSelectedNodeId(null)
  }, [investigationId])

  const numericNodeId = selectedNodeId && /^\d+$/.test(selectedNodeId) ? Number(selectedNodeId) : null
  const { data: drilldown } = useQuery({
    queryKey: ['entity-drilldown', investigationId, numericNodeId],
    queryFn: () => api<any>(`/api/v1/investigations/${investigationId}/entities/${numericNodeId}`),
    enabled: !!investigationId && !!numericNodeId,
  })

  const { data: pathData } = useQuery({
    queryKey: ['graph-path', investigationId, pathSource, pathTarget, directedPath],
    queryFn: () => api<any>(`/api/v1/investigations/${investigationId}/graph/path?source_id=${pathSource}&target_id=${pathTarget}&directed=${directedPath}`),
    enabled: !!investigationId && !!pathSource && !!pathTarget && pathSource !== pathTarget,
  })

  const highlightedNodeIds = useMemo(() => new Set<string>((pathData?.nodes || []).map((n: any) => String(n.id))), [pathData])
  const highlightedEdgeIds = useMemo(() => new Set<string>((pathData?.edges || []).map((e: any) => `r${e.id}`)), [pathData])

  const displayEdges = useMemo(() => {
    if (!graph) return [] as any[]
    const rawEdges = graph.edges || []
    if (relationshipView === 'all') return rawEdges
    const bundles = relationshipView === 'groups' ? graph.relationship_family_bundles : graph.relationship_bundles
    const grouped = (bundles || []).map((bundle: any) => {
      const typeNames = Object.keys(bundle.typeBreakdown || {})
      const label = relationshipView === 'groups'
        ? `${bundle.relationshipFamily.replace(/_/g, ' ')} × ${bundle.count}`
        : `${bundle.relationshipType.replace(/_/g, ' ')} × ${bundle.count}`
      return {
        id: bundle.id, source: bundle.source, target: bundle.target,
        label: typeNames.length > 1 && relationshipView === 'groups' ? `${label} · ${typeNames.length} types` : label,
        type: 'bezier', data: { ...bundle, isBundle: true },
      }
    })
    const revealed = rawEdges.filter((edge: any) => revealedMemberIds.includes(String(edge.id)))
    return [...grouped, ...revealed]
  }, [graph, relationshipView, revealedMemberIds])

  const availableTypes = useMemo(() => {
    const counts = new Map<string, number>()
    for (const n of graph?.nodes || []) {
      const t = String(n.data?.entityType || 'default')
      counts.set(t, (counts.get(t) || 0) + 1)
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1])
  }, [graph])

  const filteredRawNodes = useMemo(() => {
    const q = nodeQuery.trim().toLowerCase()
    return (graph?.nodes || []).filter((n: any) => {
      const etype = String(n.data?.entityType || '')
      if (typeFilter !== 'all' && etype !== typeFilter) return false
      if (!q) return true
      const hay = `${n.data?.label || ''} ${n.data?.value || ''} ${etype} ${n.data?.probabilityLabel || ''}`.toLowerCase()
      return hay.includes(q)
    })
  }, [graph, nodeQuery, typeFilter])

  const visibleNodeIds = useMemo(() => new Set<string>(filteredRawNodes.map((n: any) => String(n.id))), [filteredRawNodes])

  const neighborIds = useMemo(() => {
    if (!focusNeighbors || !selectedNodeId) return null
    const set = new Set<string>([selectedNodeId])
    for (const e of graph?.edges || []) {
      if (String(e.source) === selectedNodeId) set.add(String(e.target))
      if (String(e.target) === selectedNodeId) set.add(String(e.source))
    }
    return set
  }, [focusNeighbors, selectedNodeId, graph])

  // Recompute computed nodes & sync into stateful ReactFlow nodes while honoring dragged positions
  useEffect(() => {
    const rawNodes = filteredRawNodes
    const total = rawNodes.length
    const clusterOffsets: Record<number, number> = {}
    const layerBuckets: Record<number, number> = {}

    const layerForType = (entityType: string): number => {
      if (['domain', 'email', 'person', 'username', 'phone', 'organization'].includes(entityType)) return 0
      if (['subdomain', 'ip', 'nameserver', 'social_profile', 'app', 'asn', 'network', 'url', 'document'].includes(entityType)) return 1
      if (['port', 'technology', 'cert', 'location', 'image', 'device', 'crypto', 'pgp_key'].includes(entityType)) return 2
      return 3
    }

    const nextNodes: Node[] = rawNodes.map((node: any, idx: number) => {
      const nid = String(node.id)
      const entityType = String(node.data?.entityType || 'default')
      let position = draggedPositionsRef.current[nid]
      if (!position) {
        if (layoutMode === 'grid') {
          position = { x: (idx % 5) * 280, y: Math.floor(idx / 5) * 155 }
        } else if (layoutMode === 'hierarchical') {
          const layer = idx === 0 ? 0 : layerForType(entityType)
          const slot = layerBuckets[layer] || 0
          layerBuckets[layer] = slot + 1
          const row = Math.floor(slot / 5)
          const col = slot % 5
          position = { x: (col - 2) * 280, y: layer * 220 + row * 130 }
        } else if (layoutMode === 'radial') {
          position = { x: 0, y: 0 }
          if (idx > 0 && total > 1) {
            const ring = Math.floor((idx - 1) / 8)
            const countInRing = Math.min(8, total - 1 - ring * 8)
            const angle = ((idx - 1) % 8) * ((2 * Math.PI) / countInRing) + ring * 0.35
            const radius = 330 + ring * 225
            position = { x: Math.round(Math.cos(angle) * radius), y: Math.round(Math.sin(angle) * radius) }
          }
        } else {
          position = { x: 0, y: 0 }
          if (idx > 0) {
            const baseAngle = entityType === 'cross_investigation' ? Math.PI * 0.5 : clusterAngle(entityType)
            const bucket = Math.round(baseAngle * 100)
            const slot = clusterOffsets[bucket] || 0
            clusterOffsets[bucket] = slot + 1
            const ring = Math.floor(slot / 5)
            const spread = ((slot % 5) - 2) * 0.25
            const radius = entityType === 'cross_investigation' ? 560 + ring * 190 : 340 + ring * 215
            position = { x: Math.round(Math.cos(baseAngle + spread) * radius), y: Math.round(Math.sin(baseAngle + spread) * radius) }
          }
        }
      }
      const dimmed = Boolean(neighborIds && !neighborIds.has(nid))
      return {
        ...node,
        id: nid,
        type: 'entity',
        position,
        selected: nid === selectedNodeId,
        draggable: !dragLocked,
        data: { ...node.data, pathHighlighted: highlightedNodeIds.has(nid), dimmed },
      }
    })
    setNodes(nextNodes)
  }, [filteredRawNodes, layoutMode, highlightedNodeIds, neighborIds, selectedNodeId, dragLocked, layoutKey, layoutVersion, setNodes])

  useEffect(() => {
    const nextEdges: Edge[] = displayEdges
      .filter((edge: any) => visibleNodeIds.has(String(edge.source)) && visibleNodeIds.has(String(edge.target)))
      .map((edge: any) => {
        const data = edge.data || {}
        const isPath = data.isBundle
          ? (data.memberRelationshipIds || []).some((id: string) => highlightedEdgeIds.has(id))
          : highlightedEdgeIds.has(String(edge.id))
        const isNeighborEdge = !neighborIds || (neighborIds.has(String(edge.source)) && neighborIds.has(String(edge.target)))
        const familyColors: Record<string, string> = { social: '#38bdf8', identity: '#c084fc', infrastructure: '#55c7a6', application_developer: '#fb923c', evidence: '#94a3b8', analytical: '#fb7185', other: '#718096' }
        const color = isPath ? '#f59e0b' : (data.cross_match ? '#f59e0b' : (familyColors[data.relationshipFamily] || '#607caa'))
        const countWidth = data.isBundle ? Math.min(5, 1.5 + Math.log2(Math.max(1, data.count || 1))) : 1.5
        const verificationStates = Object.keys(data.verificationBreakdown || {})
        const disputed = verificationStates.some((value: string) => /disput|contradict/i.test(value))
        const inferred = Boolean(data.isInferred) || verificationStates.includes('inferred')
        return {
          ...edge,
          id: String(edge.id), source: String(edge.source), target: String(edge.target),
          type: 'bezier', animated: isPath || Boolean(edge.animated),
          markerEnd: { type: MarkerType.ArrowClosed, color },
          style: {
            stroke: color, strokeWidth: isPath ? 3 : countWidth,
            strokeDasharray: data.cross_match ? '5 4' : disputed ? '2 5' : inferred ? '8 5' : undefined,
            opacity: isNeighborEdge ? 0.88 : 0.14,
          },
          labelStyle: { fill: '#d0dced', fontSize: 9, opacity: isNeighborEdge ? 0.9 : 0.1 },
          labelBgStyle: { fill: '#0b1321' }, labelBgPadding: [4, 3] as [number, number],
        }
      })
    setEdges(nextEdges)
  }, [displayEdges, visibleNodeIds, highlightedEdgeIds, neighborIds, setEdges])

  const writePositions = useCallback((positions: Positions) => {
    draggedPositionsRef.current = positions
    if (layoutKey) {
      try { localStorage.setItem(layoutKey, JSON.stringify(positions)) } catch { /* Storage is optional. */ }
    }
    setLayoutVersion(version => version + 1)
  }, [layoutKey])

  const recordPositionChange = useCallback((positions: Positions) => {
    history.current.undo = [...history.current.undo.slice(-31), draggedPositionsRef.current]
    history.current.redo = []
    writePositions(positions)
  }, [writePositions])

  const handleNodeDragStop = useCallback((_event: unknown, node: Node) => {
    recordPositionChange({ ...draggedPositionsRef.current, [node.id]: { x: node.position.x, y: node.position.y } })
  }, [recordPositionChange])

  const restorePositionChange = (direction: 'undo' | 'redo') => {
    const snapshot = history.current[direction].pop()
    if (!snapshot) return
    history.current[direction === 'undo' ? 'redo' : 'undo'].push(draggedPositionsRef.current)
    writePositions(snapshot)
  }

  const resetLayout = () => {
    recordPositionChange({})
    setTimeout(() => rf.fitView({ padding: 0.2, duration: 350 }), 60)
  }

  const switchLayout = (mode: GraphLayout) => {
    setLayoutMode(mode)
    setTimeout(() => rf.fitView({ padding: 0.2, duration: 350 }), 60)
  }

  const centerOnSelected = () => {
    if (!selectedNodeId) return
    const current = nodes.find((n) => n.id === selectedNodeId)
    if (current) {
      rf.setCenter(current.position.x + 120, current.position.y + 42, { zoom: 1.1, duration: 350 })
    }
  }

  const selectedNode = useMemo(() => nodes.find((n) => n.id === selectedNodeId) || null, [nodes, selectedNodeId])
  const metrics = graph?.metrics
  const selData = selectedNode?.data as any
  const selMeta = selData?.meta || {}
  const selImg = selData?.entityType === 'image'
    ? String(selData.value || '')
    : (typeof selMeta.avatar_url === 'string' && selMeta.avatar_url.startsWith('http') ? selMeta.avatar_url : '')
  const entityOptions = (graph?.nodes || []).filter((n: any) => /^\d+$/.test(String(n.id)))

  return <div className="page-stack graph-page">
    <div className="page-heading">
      <div><div className="eyebrow">KNOWLEDGE GRAPH 2.0</div><h1>Interactive Intelligence Graph</h1><p>Touch-friendly drag, pinch zoom, shortest-path trace, and instant Entity → Evidence drill-down.</p></div>
      <div className="graph-controls-top">
        <div className="graph-select"><span>INVESTIGATION</span><select value={investigationId} onChange={(e) => { draggedPositionsRef.current = {}; setSelectedId(e.target.value); setSelectedNodeId(null); setSelectedEdge(null); setPathSource(''); setPathTarget('') }}><option value="">Select investigation</option>{list?.items.map((item) => <option value={item.id} key={item.id}>{item.title}</option>)}</select></div>
        <div className="layout-pills">
          {(['standard', 'clusters', 'infrastructure', 'identity', 'evidence'] as const).map((m) => (
            <button key={m} className={graphMode === m ? 'active' : ''} onClick={() => setGraphMode(m)}>{m}</button>
          ))}
        </div>
        <div className="layout-pills">
          {(['constellation', 'hierarchical', 'radial', 'grid'] as const).map((mode) => (
            <button key={mode} className={layoutMode === mode ? 'active' : ''} onClick={() => switchLayout(mode)}>{mode}</button>
          ))}
        </div>
        <div className="layout-pills" role="group" aria-label="Graph view mode">
          <button type="button" className={viewMode === 'canvas' ? 'active' : ''} onClick={() => setViewMode('canvas')}>Canvas</button>
          <button type="button" className={viewMode === 'list' ? 'active' : ''} onClick={() => setViewMode('list')}>List view</button>
        </div>
        <Button size="sm" variant="secondary" className="mobile-only-inline" onClick={() => setMobileFiltersOpen((v) => !v)}>
          {mobileFiltersOpen ? 'Hide filters' : 'Filters & path'}
        </Button>
        {nodes.length > 0 && (
          <Button size="sm" variant="secondary" onClick={() => downloadSvgDrawing(nodes, edges, detail?.investigation?.title || 'investigation')}>
            <Download size={13}/> SVG
          </Button>
        )}
      </div>
    </div>

    {investigationId && mobileFiltersOpen && (
      <Card className="graph-filter-bar">
        <div className="graph-search-box">
          <Search size={14}/>
          <input
            className="input"
            placeholder="Filter nodes by name, value, type, or probability..."
            value={nodeQuery}
            onChange={(e) => setNodeQuery(e.target.value)}
          />
          <select className="input" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
            <option value="all">All types ({graph?.nodes?.length || 0})</option>
            {availableTypes.map(([t, c]) => (
              <option key={t} value={t}>{t.replace(/_/g, ' ')} ({c})</option>
            ))}
          </select>
          <Button
            size="sm"
            variant={focusNeighbors ? 'primary' : 'secondary'}
            onClick={() => setFocusNeighbors((v) => !v)}
            title="Dim non-neighbor nodes when inspecting a node"
          >
            <Focus size={13}/> {focusNeighbors ? 'Focusing neighbors' : 'Focus neighbors'}
          </Button>
        </div>
        <label className="conf-slider">
          <span>Min confidence: <b>{Math.round(minConfidence * 100)}%</b></span>
          <input type="range" min={0} max={0.95} step={0.05} value={minConfidence} onChange={(e) => setMinConfidence(Number(e.target.value))}/>
        </label>
        <div className="pathfinder-controls">
          <Route size={14}/>
          <select className="input" value={pathSource} onChange={(e) => setPathSource(e.target.value)}>
            <option value="">Path from entity...</option>
            {entityOptions.map((n: any) => <option key={n.id} value={n.id}>{n.data.entityType}: {n.data.label}</option>)}
          </select>
          <span>→</span>
          <select className="input" value={pathTarget} onChange={(e) => setPathTarget(e.target.value)}>
            <option value="">Path to entity...</option>
            {entityOptions.map((n: any) => <option key={n.id} value={n.id}>{n.data.entityType}: {n.data.label}</option>)}
          </select>
          <label className="graph-path-directed"><input type="checkbox" checked={directedPath} onChange={(event) => setDirectedPath(event.target.checked)}/> Directed path</label>
          {pathData && (
            <Badge className={pathData.found ? 'status-completed' : 'status-warning'}>
              {pathData.found ? `${pathData.length} hop(s)` : 'No path'}
            </Badge>
          )}
        </div>
        <div className="graph-relationship-controls">
          <div className="graph-filter-heading"><b>Relationship display & filters</b><span>{graph?.pagination?.eligible_relationships ?? 0} eligible · {graph?.pagination?.omitted_relationships_due_to_node_page ?? 0} not loaded on this entity page</span></div>
          <div className="layout-pills" role="group" aria-label="Relationship display mode">
            <button className={relationshipView === 'compact' ? 'active' : ''} onClick={() => setRelationshipView('compact')}>Compact relationships</button>
            <button className={relationshipView === 'groups' ? 'active' : ''} onClick={() => setRelationshipView('groups')}>Relationship groups</button>
            <button className={relationshipView === 'all' ? 'active' : ''} onClick={() => setRelationshipView('all')}>Show all relationships</button>
            <Button size="sm" variant="secondary" onClick={() => { setRelationshipView('all'); setRelationshipTypes([]); setRelationshipFamilies([]); setTypeFilter('all'); setNodeQuery(''); setMinConfidence(0); setFocusEntityId(''); setGraphMode('standard'); setGraphOffset(0) }}>Show all relationships and clear filters</Button>
          </div>
          <details className="graph-filter-details" open>
            <summary>Relationship families and actual types</summary>
            <div className="graph-filter-chip-list">
              {(graph?.facets?.relationship_families || []).map((facet: any) => <label key={facet.value} className="graph-filter-chip"><input type="checkbox" checked={relationshipFamilies.includes(facet.value)} onChange={() => { setGraphOffset(0); setRelationshipFamilies((current) => current.includes(facet.value) ? current.filter((v) => v !== facet.value) : [...current, facet.value]) }}/>{facet.value.replace(/_/g, ' ')} <small>{facet.count}</small></label>)}
            </div>
            <div className="graph-filter-chip-list graph-filter-types">
              {(graph?.facets?.relationship_types || []).map((facet: any) => <label key={facet.value} className="graph-filter-chip"><input type="checkbox" checked={relationshipTypes.includes(facet.value)} onChange={() => { setGraphOffset(0); setRelationshipTypes((current) => current.includes(facet.value) ? current.filter((v) => v !== facet.value) : [...current, facet.value]) }}/>{facet.value.replace(/_/g, ' ')} <small>{facet.count}</small></label>)}
            </div>
          </details>
          <div className="graph-focus-controls">
            <label>Focus entity<select className="input" value={focusEntityId} onChange={(event) => { setGraphOffset(0); setFocusEntityId(event.target.value) }}><option value="">No focus</option>{entityOptions.map((node: any) => <option key={node.id} value={node.id}>{node.data.entityType}: {node.data.label}</option>)}</select></label>
            <label>Neighborhood<select className="input" value={neighborDepth} onChange={(event) => { setGraphOffset(0); setNeighborDepth(Number(event.target.value)) }}><option value={1}>1 hop</option><option value={2}>2 hops</option><option value={3}>3 hops</option></select></label>
            <label>Direction<select className="input" value={focusDirection} onChange={(event) => { setGraphOffset(0); setFocusDirection(event.target.value as 'both' | 'incoming' | 'outgoing') }}><option value="both">Both</option><option value="incoming">Incoming only</option><option value="outgoing">Outgoing only</option></select></label>
            <div className="graph-page-controls"><Button size="sm" variant="secondary" disabled={!graphOffset} onClick={() => setGraphOffset((value) => Math.max(0, value - (graph?.pagination?.limit || 250)))}>Previous entities</Button><span>{graphOffset + 1}–{Math.min(graphOffset + (graph?.pagination?.limit || 250), graph?.pagination?.total_entities || 0)} / {graph?.pagination?.total_entities || 0}</span><Button size="sm" variant="secondary" disabled={!graph?.pagination?.has_more} onClick={() => setGraphOffset((value) => value + (graph?.pagination?.limit || 250))}>Next entities</Button></div>
          </div>
          {graph?.pagination?.omitted_relationships_due_to_node_page > 0 && <div className="graph-page-warning">{graph.pagination.omitted_relationships_due_to_node_page} relationships connect to entities on other pages and are not drawn on this page. Browse the remaining entity pages; graph-wide edge loading is not yet implemented.</div>}
        </div>
      </Card>
    )}

    {!investigationId ? (
      <Card><EmptyState icon={<GitFork size={22}/>} title="No graph data" description="Create an investigation and run collection to populate a knowledge graph."/></Card>
    ) : (
      <div className="graph-layout">
        {viewMode === 'list' ? (
          <Card className="graph-list-view">
            <div className="card-heading">
              <div>
                <h2>Compact relationship &amp; entity view</h2>
                <p>{filteredRawNodes.length} entities · {displayEdges.length} relationship items · Tap any item to inspect provenance</p>
              </div>
              <Button size="sm" variant="secondary" onClick={() => setViewMode('canvas')}>Open canvas</Button>
            </div>
            <div className="graph-mobile-list">
              {displayEdges.length ? displayEdges.map((edge: any) => {
                const srcNode = nodes.find((n) => n.id === String(edge.source))
                const tgtNode = nodes.find((n) => n.id === String(edge.target))
                return (
                  <button
                    key={String(edge.id)}
                    type="button"
                    className="graph-list-card"
                    onClick={() => { setSelectedEdge(edge); setSelectedNodeId(null) }}
                  >
                    <div className="graph-list-chain">
                      <b>{(srcNode?.data as any)?.label || edge.source}</b>
                      <Badge>{String(edge.label || 'link')}</Badge>
                      <b>{(tgtNode?.data as any)?.label || edge.target}</b>
                    </div>
                    <small className="muted">
                      {edge.data?.isBundle
                        ? `${edge.data.count} records · ${edge.data.relationshipFamily}`
                        : edge.data?.cross_match ? 'Unscored candidate' : `${edge.data?.verificationStatus || 'observed'} · ${Math.round(Number(edge.data?.confidence || 0) * 100)}% confidence`}
                    </small>
                  </button>
                )
              }) : <div className="empty-inline">No relationships match the current filters.</div>}
            </div>
          </Card>
        ) : (
          <Card className="graph-canvas">
          <div className="graph-toolbar" aria-label="Graph canvas controls">
            <span><i className="status-dot"/> {nodes.length} nodes <i>·</i> {edges.length} edges {metrics ? `· density ${metrics.density}` : ''}</span>
            <div className="graph-canvas-actions">
              <button type="button" className="graph-tool-btn" onClick={() => rf.zoomIn({ duration: 200 })} title="Zoom in" aria-label="Zoom in"><ZoomIn size={13}/></button>
              <button type="button" className="graph-tool-btn" onClick={() => rf.zoomOut({ duration: 200 })} title="Zoom out" aria-label="Zoom out"><ZoomOut size={13}/></button>
              <button type="button" className="graph-tool-btn" onClick={() => rf.fitView({ padding: 0.2, duration: 300 })} title="Fit view"><Maximize2 size={13}/> Fit</button>
              <button type="button" className="graph-tool-btn" onClick={resetLayout} title="Reset dragged node positions"><RotateCcw size={13}/> Reset</button>
              <button type="button" className="graph-tool-btn" disabled={!history.current.undo.length} onClick={() => restorePositionChange('undo')}>Undo move</button>
              <button type="button" className="graph-tool-btn" disabled={!history.current.redo.length} onClick={() => restorePositionChange('redo')}>Redo move</button>
              <button type="button" className={`graph-tool-btn ${dragLocked ? 'active' : ''}`} onClick={() => setDragLocked((v) => !v)} title={dragLocked ? 'Unlock node dragging' : 'Lock node positions'}>
                {dragLocked ? <Lock size={13}/> : <Unlock size={13}/>} {dragLocked ? 'Locked' : 'Drag'}
              </button>
              <button type="button" className={`graph-tool-btn ${showMinimap ? 'active' : ''}`} onClick={() => setShowMinimap((v) => !v)} title="Toggle minimap" aria-label="Toggle minimap" aria-pressed={showMinimap}><MapIcon size={13}/></button>
              <Badge>{detail?.investigation?.target || 'Target'}</Badge>
            </div>
          </div>
          <div className="graph-viewport">
          {nodes.length ? (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeDragStop={handleNodeDragStop}
              fitView
              fitViewOptions={{ padding: 0.22 }}
              minZoom={0.12}
              maxZoom={2.5}
              panOnDrag={true}
              zoomOnPinch={true}
              zoomOnScroll={!narrow}
              zoomOnDoubleClick={false}
              preventScrolling={!narrow && !dragLocked}
              nodesDraggable={!dragLocked}
              nodesConnectable={false}
              elementsSelectable={true}
              nodeDragThreshold={2}
              onNodeClick={(_e, node) => { setSelectedNodeId(node.id); setSelectedEdge(null) }}
              onNodeDoubleClick={(_e, node) => {
                setSelectedNodeId(node.id)
                setSelectedEdge(null)
                if (/^\d+$/.test(String(node.id))) setGuideEntityId(Number(node.id))
              }}
              onEdgeClick={(_e, edge) => { setSelectedEdge(edge); setSelectedNodeId(null) }}
              onPaneClick={() => { setSelectedNodeId(null); setSelectedEdge(null) }}
            >
              <Background color="#26344a" gap={22}/>
              {showMinimap && <MiniMap nodeColor="#416a9d" maskColor="#070c15cc" pannable zoomable/>}
              <Controls showInteractive={!dragLocked}/>
            </ReactFlow>
          ) : (
            <EmptyState icon={<GitFork size={22}/>} title="Drawing is empty" description="Adjust filters or start collection in the workspace." action={<Link className="text-link" to={`/investigations/${investigationId}`}>Open investigation <ArrowLeft size={14}/></Link>}/>
          )}
          </div>
          </Card>
        )}

        <div className="graph-sidebar-stack">
          {selectedEdge && (
            <Card className="graph-inspector">
              <div className="card-heading">
                <div><h2>Relationship provenance</h2><p>{String(selectedEdge.label || 'link')}</p></div>
                <div className="row-actions">
                  {!selectedEdge.data?.isBundle && selectedEdge.data?.probabilityLabel && (
                    <Badge className={`prob-badge prob-${selectedEdge.data?.probabilityLevel || 'moderate'}`}>
                      {selectedEdge.data.probabilityLabel}
                    </Badge>
                  )}
                  {selectedEdge.data?.isBundle
                    ? <Badge>{selectedEdge.data.count} relationship records</Badge>
                    : <Badge>{selectedEdge.data?.cross_match ? "Unscored candidate" : Math.round(Number(selectedEdge.data?.confidence || 0) * 100) + "/100 score"}</Badge>}
                </div>
              </div>
              <p className="inspector-desc">{selectedEdge.data?.isBundle
                ? `Visualization bundle only: ${selectedEdge.data.count} original relation record(s); member confidence values are not combined.`
                : (selectedEdge.data?.explanation || 'Observed relationship.')}</p>
              <div className="inspector-meta-list">
                {selectedEdge.data?.isBundle ? <>
                  <small>Family/type: <b>{selectedEdge.data.relationshipFamily} / {selectedEdge.data.relationshipType}</b></small>
                  <small>Type breakdown: <b>{Object.entries(selectedEdge.data.typeBreakdown || {}).map(([type, count]) => `${type} (${count})`).join(' · ')}</b></small>
                  <small>Evidence references: <b>{selectedEdge.data.evidenceCount}</b> · Distinct provenance source IDs: <b>{selectedEdge.data.distinctProvenanceSourceIds}</b> · independent corroboration: <b>not established</b></small>
                  <small>Verification breakdown: <b>{Object.entries(selectedEdge.data.verificationBreakdown || {}).map(([status, count]) => `${status} (${count})`).join(' · ')}</b></small>
                  <small>Confidence values: <b>{(selectedEdge.data.confidenceDistribution?.values || []).map((value: number) => `${Math.round(value * 100)}%`).join(', ')}</b></small>
                  <small>First / last seen: <b>{selectedEdge.data.firstSeen || 'unknown'} / {selectedEdge.data.lastSeen || 'unknown'}</b></small>
                </> : <>
                  <small>Verification: <b>{selectedEdge.data?.verificationStatus || 'unknown'}</b></small>
                  <small>Direction: <b>{selectedEdge.data?.direction || 'source → target'}</b> · Type: <b>{selectedEdge.data?.isInferred ? 'Inferred' : 'directed record'}</b></small>
                  {(selectedEdge.data?.probabilityFactors || []).length > 0 && <small>Interpretation basis: {(selectedEdge.data.probabilityFactors as string[]).join(' · ')}</small>}
                  {(selectedEdge.data?.evidenceIds || []).length > 0 && <div className="row-actions" aria-label="Supporting evidence">
                    {(selectedEdge.data.evidenceIds as number[]).map(eid =>
                      <Link key={eid} className="text-link" to={`/investigations/${investigationId}?tab=evidence&evidenceId=${eid}`}>Evidence {eid}</Link>
                    )}
                  </div>}
                  {(selectedEdge.data?.sources || []).length > 0 && <small>Sources: {(selectedEdge.data.sources as string[]).join(', ')}</small>}
                  {(selectedEdge.data?.collectionSource || selectedEdge.data?.firstSeen || selectedEdge.data?.lastSeen) && <small>Collection: {selectedEdge.data.collectionSource || 'unknown'} · first {selectedEdge.data.firstSeen || 'unknown'} · last {selectedEdge.data.lastSeen || 'unknown'}</small>}
                </>}
              </div>
              {selectedEdge.data?.isBundle && <div className="graph-bundle-members"><div className="row-actions"><b>Underlying records</b><Button size="sm" variant="secondary" onClick={() => setRelationshipView('all')}>Show all members</Button></div>
                {(selectedEdge.data.members || []).map((member: any) => <div className="graph-bundle-member" key={member.id}><span><b>{member.data?.relationshipType || member.label}</b><small>R{member.data?.relationshipId ?? member.id} · {member.data?.verificationStatus || 'unknown'} · {Math.round(Number(member.data?.confidence || 0) * 100)}% · {member.data?.sources?.join(', ') || 'source unknown'} · evidence {(member.data?.evidenceIds || []).map((id: number) => `E${id}`).join(', ') || 'unknown'}</small><small>{member.data?.explanation || 'No explanation recorded.'}</small></span><Button size="sm" variant="secondary" onClick={() => { setRevealedMemberIds((current) => current.includes(String(member.id)) ? current : [...current, String(member.id)]); setSelectedEdge(member); setSelectedNodeId(null) }}>Reveal</Button></div>)}
              </div>}
            </Card>
          )}

          {selData && (
            <Card className="graph-inspector">
              <div className="card-heading">
                <div><h2>Selected node</h2><p>{String(selData.entityType || '').replace(/_/g, ' ')}</p></div>
                <div className="row-actions">
                  {selData.probabilityLabel && (
                    <Badge className={`prob-badge prob-${selData.probabilityLevel || 'moderate'}`}>
                      {selData.probabilityLabel}
                    </Badge>
                  )}
                  <Badge>{selData.cross_match ? "Unscored candidate" : Math.round(Number(selData.confidence || 0) * 100) + "%"}</Badge>
                </div>
              </div>
              {selImg && <AuthenticatedImage className="inspector-img" source={selImg} alt={selData.label} referrerPolicy="no-referrer"/>}
              <b className="inspector-title">{selData.label}</b>
              <code className="inspector-val">{selData.value}</code>
              <div className="row-actions">
                <Button size="sm" variant="secondary" onClick={centerOnSelected}>
                  <Crosshair size={13}/> Center node
                </Button>
                {numericNodeId && (
                  <Button size="sm" variant="secondary" onClick={() => setGuideEntityId(numericNodeId)}>
                    <Compass size={13}/> Verify guide
                  </Button>
                )}
              </div>
              {drilldown && (
                <div className="drilldown-block">
                  <small>Sources ({drilldown.sources.length}): {drilldown.sources.join(', ') || 'Initial target'}</small>
                  <small>Relationships: {drilldown.relationships.length} · Evidence: {drilldown.supporting_evidence.length}</small>
                  {drilldown.supporting_evidence.slice(0, 4).map((ev: any) => (
                    <div key={ev.id} className="drilldown-ev">
                      <code>E{ev.id}</code> <span>{ev.source_name} ({ev.freshness_status}, rel {Math.round(ev.source_reliability * 100)}%)</span>
                    </div>
                  ))}
                  {drilldown.contradictions.length > 0 && (
                    <div className="drilldown-warn">{drilldown.contradictions.length} contradiction(s) linked to this entity.</div>
                  )}
                </div>
              )}
              {selData.entityType === 'cross_investigation' && selMeta.investigation_id && (
                <Link className="secondary-action" to={`/investigations/${selMeta.investigation_id}`}>Open linked investigation <ExternalLink size={12}/></Link>
              )}
              {String(selData.value || '').startsWith('http') && (
                <a className="secondary-action" href={selData.value} target="_blank" rel="noreferrer">Open source URL <ExternalLink size={12}/></a>
              )}
              {['domain', 'subdomain', 'ip', 'email', 'username', 'person', 'phone', 'crypto', 'image', 'asn', 'cert', 'organization'].includes(selData.entityType) && (
                <Button size="sm" onClick={() => {
                  const ttype = selData.entityType === 'subdomain' ? 'domain' : (selData.entityType === 'person' ? 'name' : selData.entityType)
                  navigate(`/investigations?new=1&targetType=${encodeURIComponent(ttype)}&target=${encodeURIComponent(selData.value)}&title=${encodeURIComponent(`Pivot: ${selData.value}`)}`)
                }}>
                  <SearchCheck size={13}/> Pivot investigation
                </Button>
              )}
            </Card>
          )}

          {metrics && (
            <Card className="graph-legend">
              <h3>Graph intelligence</h3>
              <div className="inspector-meta-list">
                <small>Connected components: <b>{metrics.connected_components}</b> · Orphans: <b>{metrics.orphan_count}</b></small>
                {metrics.top_degree_hubs?.length > 0 && <small>Top hubs: {metrics.top_degree_hubs.slice(0, 3).map((h: any) => `${h.label} (${h.degree})`).join(', ')}</small>}
                {metrics.bridge_entities?.length > 0 && <small>Bridge nodes: {metrics.bridge_entities.slice(0, 3).map((b: any) => b.label).join(', ')}</small>}
              </div>
              <div className="graph-tip"><Info size={15}/><p>Drag any node freely, pinch or use the zoom buttons, click to inspect, or <b>double-click any node</b> for step-by-step discovery &amp; verification instructions.</p></div>
            </Card>
          )}
        </div>
      </div>
    )}
    {guideEntityId !== null && investigationId && (
      <FindingGuideModal
        investigationId={Number(investigationId)}
        entityId={guideEntityId}
        onClose={() => setGuideEntityId(null)}
      />
    )}
  </div>
}

export function GraphPage() {
  return (
    <ReactFlowProvider>
      <GraphCanvasInner />
    </ReactFlowProvider>
  )
}
