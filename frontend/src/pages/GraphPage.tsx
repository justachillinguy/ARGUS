import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Background, Controls, Handle, MarkerType, MiniMap, Node, Edge, NodeProps, Position, ReactFlow } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, AtSign, Building2, Coins, Compass, Cpu, Download, ExternalLink, FileText, Focus, GitFork, Globe2,
  Image as ImageIcon, Info, KeyRound, Mail, MapPin, Network, Phone, Plug, Route, Search, SearchCheck,
  ShieldAlert, Smartphone, Sparkles, Target, User,
} from 'lucide-react'
import { api, Investigation, mediaUrl } from '../lib/api'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/EmptyState'
import { FindingGuideModal } from '../components/FindingGuideModal'

const nodeAccent: Record<string, string> = {
  domain: '#6c98d5', ip: '#55c7a6', subdomain: '#ae91ec', nameserver: '#e0ad63',
  technology: '#df8298', network: '#6bbedb', email: '#60a5fa', username: '#c084fc',
  social_profile: '#38bdf8', image: '#f472b6', location: '#34d399', port: '#fbbf24',
  breach: '#fb7185', vulnerability: '#f87171', threat_indicator: '#ef4444', phone: '#22d3ee',
  crypto: '#facc15', app: '#fb923c', asn: '#6bbedb', organization: '#a3e635',
  device: '#f59e0b', person: '#2dd4bf', pgp_key: '#e0ad63', cert: '#a78bfa',
  hash: '#f97316', url: '#38bdf8', evidence: '#94a3b8', cross_investigation: '#f59e0b',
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
    case 'evidence': return <FileText size={13}/>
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
    ? (String(d.value || '').startsWith('upload://') ? mediaUrl(String(d.value)) : String(d.value || ''))
    : (typeof meta.avatar_url === 'string' && meta.avatar_url.startsWith('http')
      ? meta.avatar_url
      : (typeof meta.icon_url === 'string' && meta.icon_url.startsWith('http') ? meta.icon_url : ''))
  const isCross = entityType === 'cross_investigation'
  const highlighted = Boolean(d.pathHighlighted)
  const dimmed = Boolean(d.dimmed)
  const probLevel = String(d.probabilityLevel || '')

  return (
    <div
      title="Double-click node to open How to Find & Verify guide"
      className={`custom-graph-node ${selected ? 'selected' : ''} ${isCross ? 'cross-node' : ''} ${highlighted ? 'path-highlight' : ''} ${dimmed ? 'dimmed-node' : ''}`}
      style={{ borderColor: highlighted ? '#f59e0b' : accent, boxShadow: selected || highlighted ? `0 0 0 2px ${highlighted ? '#f59e0b' : accent}, 0 14px 32px #0008` : `0 10px 26px #0006` }}
    >
      <Handle type="target" position={Position.Top} style={{ background: accent, width: 7, height: 7, border: 0 }}/>
      <div className="cgn-head">
        <span className="cgn-type" style={{ color: accent }}>
          {nodeIcon(entityType)} {entityType.replace(/_/g, ' ')}
        </span>
        <span className={`cgn-conf ${probLevel ? `prob-${probLevel}` : ''}`}>
          {d.probabilityLabel ? `${d.probabilityLabel} · ` : ''}{Math.round(Number(d.confidence || 0) * 100)}%
        </span>
      </div>
      <div className="cgn-body">
        {rawImg && <img className="cgn-thumb" src={rawImg} alt={d.label} referrerPolicy="no-referrer"/>}
        <div className="cgn-text">
          <b>{d.label}</b>
          <small className="mono">{d.value}</small>
        </div>
      </div>
      <Handle type="source" position={Position.Bottom} style={{ background: accent, width: 7, height: 7, border: 0 }}/>
    </div>
  )
}

const nodeTypes = { entity: EntityGraphNode }

function clusterAngle(entityType: string): number {
  if (['ip', 'network', 'asn', 'port', 'domain', 'subdomain', 'nameserver', 'cert', 'url'].includes(entityType)) return -Math.PI * 0.75
  if (['social_profile', 'username', 'person', 'email', 'organization', 'phone', 'app'].includes(entityType)) return -Math.PI * 0.25
  if (['image', 'device', 'location', 'evidence'].includes(entityType)) return Math.PI * 0.75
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
    const x1 = s.x - minX + 110
    const y1 = s.y - minY + 38
    const x2 = t.x - minX + 110
    const y2 = t.y - minY + 38
    const dash = (e.data as any)?.cross_match ? 'stroke-dasharray="6 4"' : ''
    return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#4e6f9c" stroke-width="1.5" ${dash}/><text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 4}" fill="#8da4c4" font-size="9" font-family="monospace" text-anchor="middle">${esc(String(e.label || ''))}</text>`
  }).join('\n')

  const nodeSvg = nodes.map((n) => {
    const d = n.data as any
    const x = n.position.x - minX
    const y = n.position.y - minY
    const accent = nodeAccent[String(d.entityType || '')] || '#6c98d5'
    return `<g transform="translate(${x},${y})"><rect width="220" height="76" rx="10" fill="#111b2b" stroke="${accent}" stroke-width="1.8"/><text x="10" y="18" fill="${accent}" font-size="9" font-family="monospace">${esc(String(d.entityType || '').toUpperCase())}</text><text x="10" y="38" fill="#e8eef9" font-size="11" font-weight="bold" font-family="sans-serif">${esc(String(d.label || '').slice(0, 28))}</text><text x="10" y="56" fill="#8298b6" font-size="9" font-family="monospace">${esc(String(d.value || '').slice(0, 32))}</text></g>`
  }).join('\n')

  const svg = `<?xml version="1.0" encoding="UTF-8"?><svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><rect width="100%" height="100%" fill="#090d17"/><text x="24" y="34" fill="#e8eef9" font-size="16" font-weight="bold" font-family="sans-serif">ARGUS Knowledge Graph — ${esc(title)}</text>${edgeSvg}${nodeSvg}</svg>`
  const blob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `argus-knowledge-graph.svg`
  link.click()
  URL.revokeObjectURL(url)
}

export function GraphPage() {
  const routeParams = useParams()
  const navigate = useNavigate()
  const [selectedId, setSelectedId] = useState(routeParams.id || '')
  const [graphMode, setGraphMode] = useState<'standard' | 'clusters' | 'infrastructure' | 'identity' | 'evidence'>('standard')
  const [layoutMode, setLayoutMode] = useState<'constellation' | 'hierarchical' | 'radial' | 'grid'>('constellation')
  const [minConfidence, setMinConfidence] = useState(0)
  const [nodeQuery, setNodeQuery] = useState('')
  const [typeFilter, setTypeFilter] = useState('all')
  const [focusNeighbors, setFocusNeighbors] = useState(false)
  const [selectedNode, setSelectedNode] = useState<any>(null)
  const [selectedEdge, setSelectedEdge] = useState<any>(null)
  const [guideEntityId, setGuideEntityId] = useState<number | null>(null)
  const [pathSource, setPathSource] = useState('')
  const [pathTarget, setPathTarget] = useState('')

  const { data: list } = useQuery({ queryKey: ['investigations'], queryFn: () => api<{items: Investigation[]}>('/api/v1/investigations') })
  const investigationId = selectedId || String(list?.items?.[0]?.id || '')
  const { data: graph } = useQuery({
    queryKey: ['graph', investigationId, graphMode, minConfidence],
    queryFn: () => api<any>(`/api/v1/investigations/${investigationId}/graph?mode=${graphMode}&min_confidence=${minConfidence}`),
    enabled: !!investigationId,
  })
  const { data: detail } = useQuery({ queryKey: ['investigation', investigationId], queryFn: () => api<any>(`/api/v1/investigations/${investigationId}`), enabled: !!investigationId })

  const numericNodeId = selectedNode && /^\d+$/.test(String(selectedNode.id)) ? Number(selectedNode.id) : null
  const { data: drilldown } = useQuery({
    queryKey: ['entity-drilldown', investigationId, numericNodeId],
    queryFn: () => api<any>(`/api/v1/investigations/${investigationId}/entities/${numericNodeId}`),
    enabled: !!investigationId && !!numericNodeId,
  })

  const { data: pathData } = useQuery({
    queryKey: ['graph-path', investigationId, pathSource, pathTarget],
    queryFn: () => api<any>(`/api/v1/investigations/${investigationId}/graph/path?source_id=${pathSource}&target_id=${pathTarget}`),
    enabled: !!investigationId && !!pathSource && !!pathTarget && pathSource !== pathTarget,
  })

  const highlightedNodeIds = useMemo(() => new Set<string>((pathData?.nodes || []).map((n: any) => String(n.id))), [pathData])
  const highlightedEdgeIds = useMemo(() => new Set<string>((pathData?.edges || []).map((e: any) => `r${e.id}`)), [pathData])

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
    if (!focusNeighbors || !selectedNode) return null
    const selId = String(selectedNode.id)
    const set = new Set<string>([selId])
    for (const e of graph?.edges || []) {
      if (String(e.source) === selId) set.add(String(e.target))
      if (String(e.target) === selId) set.add(String(e.source))
    }
    return set
  }, [focusNeighbors, selectedNode, graph])

  const nodes = useMemo(() => {
    const rawNodes = filteredRawNodes
    const total = rawNodes.length
    const clusterOffsets: Record<number, number> = {}
    const layerBuckets: Record<number, number> = {}

    const layerForType = (entityType: string): number => {
      if (['domain', 'email', 'person', 'username', 'phone', 'organization'].includes(entityType)) return 0
      if (['subdomain', 'ip', 'nameserver', 'social_profile', 'app', 'asn', 'network', 'url'].includes(entityType)) return 1
      if (['port', 'technology', 'cert', 'location', 'image', 'device', 'crypto', 'pgp_key'].includes(entityType)) return 2
      return 3
    }

    return rawNodes.map((node: any, idx: number) => {
      const entityType = String(node.data?.entityType || 'default')
      let position = { x: 0, y: 0 }
      if (layoutMode === 'grid') {
        position = { x: (idx % 5) * 260, y: Math.floor(idx / 5) * 145 }
      } else if (layoutMode === 'hierarchical') {
        const layer = idx === 0 ? 0 : layerForType(entityType)
        const slot = layerBuckets[layer] || 0
        layerBuckets[layer] = slot + 1
        const row = Math.floor(slot / 5)
        const col = slot % 5
        position = { x: (col - 2) * 265, y: layer * 210 + row * 120 }
      } else if (layoutMode === 'radial') {
        if (idx > 0 && total > 1) {
          const ring = Math.floor((idx - 1) / 8)
          const countInRing = Math.min(8, total - 1 - ring * 8)
          const angle = ((idx - 1) % 8) * ((2 * Math.PI) / countInRing) + ring * 0.35
          const radius = 310 + ring * 210
          position = { x: Math.round(Math.cos(angle) * radius), y: Math.round(Math.sin(angle) * radius) }
        }
      } else if (idx > 0) {
        const baseAngle = entityType === 'cross_investigation' ? Math.PI * 0.5 : clusterAngle(entityType)
        const bucket = Math.round(baseAngle * 100)
        const slot = clusterOffsets[bucket] || 0
        clusterOffsets[bucket] = slot + 1
        const ring = Math.floor(slot / 5)
        const spread = ((slot % 5) - 2) * 0.24
        const radius = entityType === 'cross_investigation' ? 540 + ring * 180 : 320 + ring * 200
        position = { x: Math.round(Math.cos(baseAngle + spread) * radius), y: Math.round(Math.sin(baseAngle + spread) * radius) }
      }
      const dimmed = Boolean(neighborIds && !neighborIds.has(String(node.id)))
      return {
        ...node,
        type: 'entity',
        position,
        data: { ...node.data, pathHighlighted: highlightedNodeIds.has(String(node.id)), dimmed },
      }
    })
  }, [filteredRawNodes, layoutMode, highlightedNodeIds, neighborIds])

  const edges = useMemo(() => (graph?.edges || [])
    .filter((edge: any) => visibleNodeIds.has(String(edge.source)) && visibleNodeIds.has(String(edge.target)))
    .map((edge: any) => {
      const isPath = highlightedEdgeIds.has(String(edge.id))
      const isNeighborEdge = !neighborIds || (neighborIds.has(String(edge.source)) && neighborIds.has(String(edge.target)))
      const color = isPath ? '#f59e0b' : (edge.data?.cross_match ? '#f59e0b' : '#607caa')
      return {
        ...edge,
        animated: isPath || Boolean(edge.animated),
        markerEnd: { type: MarkerType.ArrowClosed, color },
        style: {
          stroke: color,
          strokeWidth: isPath ? 2.8 : (edge.data?.cross_match ? 2.0 : 1.5),
          strokeDasharray: edge.data?.cross_match ? '5 4' : undefined,
          opacity: isNeighborEdge ? 1 : 0.16,
        },
        labelStyle: { fill: '#b3c2d9', fontSize: 10, opacity: isNeighborEdge ? 1 : 0.2 },
        labelBgStyle: { fill: '#0b1321' },
        labelBgPadding: [4, 3] as [number, number],
      }
    }), [graph, visibleNodeIds, highlightedEdgeIds, neighborIds])

  const metrics = graph?.metrics
  const selData = selectedNode?.data
  const selMeta = selData?.meta || {}
  const selImg = selData?.entityType === 'image'
    ? (String(selData.value || '').startsWith('upload://') ? mediaUrl(String(selData.value)) : String(selData.value || ''))
    : (typeof selMeta.avatar_url === 'string' && selMeta.avatar_url.startsWith('http') ? selMeta.avatar_url : '')
  const entityOptions = (graph?.nodes || []).filter((n: any) => /^\d+$/.test(String(n.id)))

  return <div className="page-stack graph-page">
    <div className="page-heading">
      <div><div className="eyebrow">KNOWLEDGE GRAPH 2.0</div><h1>Intelligence graph workspace</h1><p>Explore clusters, centrality hubs, bridge entities, shortest paths, and full provenance chains.</p></div>
      <div className="graph-controls-top">
        <div className="graph-select"><span>INVESTIGATION</span><select value={investigationId} onChange={(e) => { setSelectedId(e.target.value); setSelectedNode(null); setSelectedEdge(null); setPathSource(''); setPathTarget('') }}><option value="">Select investigation</option>{list?.items.map((item) => <option value={item.id} key={item.id}>{item.title}</option>)}</select></div>
        <div className="layout-pills">
          {(['standard', 'clusters', 'infrastructure', 'identity', 'evidence'] as const).map((m) => (
            <button key={m} className={graphMode === m ? 'active' : ''} onClick={() => setGraphMode(m)}>{m}</button>
          ))}
        </div>
        <div className="layout-pills">
          {(['constellation', 'hierarchical', 'radial', 'grid'] as const).map((mode) => (
            <button key={mode} className={layoutMode === mode ? 'active' : ''} onClick={() => setLayoutMode(mode)}>{mode}</button>
          ))}
        </div>
        {nodes.length > 0 && (
          <Button size="sm" variant="secondary" onClick={() => downloadSvgDrawing(nodes, edges, detail?.investigation?.title || 'investigation')}>
            <Download size={13}/> SVG
          </Button>
        )}
      </div>
    </div>

    {investigationId && (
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
          {pathData && (
            <Badge className={pathData.found ? 'status-completed' : 'status-warning'}>
              {pathData.found ? `${pathData.length} hop(s)` : 'No path'}
            </Badge>
          )}
        </div>
      </Card>
    )}

    {!investigationId ? (
      <Card><EmptyState icon={<GitFork size={22}/>} title="No graph data" description="Create an investigation and run collection to populate a knowledge graph."/></Card>
    ) : (
      <div className="graph-layout">
        <Card className="graph-canvas">
          <div className="graph-toolbar">
            <span><i className="status-dot"/> {nodes.length} nodes <i>·</i> {edges.length} edges {metrics ? `· density ${metrics.density} · ${metrics.connected_components} component(s)` : ''}</span>
            <Badge>{detail?.investigation?.target || 'Loading target'}</Badge>
          </div>
          {nodes.length ? (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              fitView
              fitViewOptions={{ padding: 0.2 }}
              nodesConnectable={false}
              elementsSelectable={true}
              onNodeClick={(_e, node) => { setSelectedNode(node); setSelectedEdge(null) }}
              onNodeDoubleClick={(_e, node) => {
                setSelectedNode(node)
                setSelectedEdge(null)
                if (/^\d+$/.test(String(node.id))) setGuideEntityId(Number(node.id))
              }}
              onEdgeClick={(_e, edge) => { setSelectedEdge(edge); setSelectedNode(null) }}
            >
              <Background color="#26344a" gap={22}/>
              <MiniMap nodeColor="#416a9d" maskColor="#070c15cc"/>
              <Controls/>
            </ReactFlow>
          ) : (
            <EmptyState icon={<GitFork size={22}/>} title="Drawing is empty" description="Adjust filters or start collection in the workspace." action={<Link className="text-link" to={`/investigations/${investigationId}`}>Open investigation <ArrowLeft size={14}/></Link>}/>
          )}
        </Card>

        <div className="graph-sidebar-stack">
          {selectedEdge && (
            <Card className="graph-inspector">
              <div className="card-heading">
                <div><h2>Relationship provenance</h2><p>{String(selectedEdge.label || 'link')}</p></div>
                <div className="row-actions">
                  {selectedEdge.data?.probabilityLabel && (
                    <Badge className={`prob-badge prob-${selectedEdge.data?.probabilityLevel || 'moderate'}`}>
                      {selectedEdge.data.probabilityLabel}
                    </Badge>
                  )}
                  <Badge>{Math.round(Number(selectedEdge.data?.confidence || 0) * 100)}%</Badge>
                </div>
              </div>
              <p className="inspector-desc">{selectedEdge.data?.explanation || 'Observed relationship.'}</p>
              <div className="inspector-meta-list">
                <small>Verification: <b>{selectedEdge.data?.verificationStatus || 'directly_observed'}</b></small>
                <small>Type: <b>{selectedEdge.data?.isInferred ? 'Inferred' : 'Directly observed'}</b></small>
                {(selectedEdge.data?.probabilityFactors || []).length > 0 && (
                  <small>Probability basis: {(selectedEdge.data.probabilityFactors as string[]).join(' · ')}</small>
                )}
                {(selectedEdge.data?.evidenceIds || []).length > 0 && (
                  <small>Supporting evidence: <code>{(selectedEdge.data.evidenceIds as number[]).map((eid) => `E${eid}`).join(', ')}</code></small>
                )}
                {(selectedEdge.data?.sources || []).length > 0 && (
                  <small>Sources: {(selectedEdge.data.sources as string[]).join(', ')}</small>
                )}
              </div>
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
                  <Badge>{Math.round(Number(selData.confidence || 0) * 100)}%</Badge>
                </div>
              </div>
              {selImg && <img className="inspector-img" src={selImg} alt={selData.label} referrerPolicy="no-referrer"/>}
              <b className="inspector-title">{selData.label}</b>
              <code className="inspector-val">{selData.value}</code>
              {numericNodeId && (
                <Button size="sm" variant="secondary" onClick={() => setGuideEntityId(numericNodeId)}>
                  <Compass size={13}/> How to find &amp; verify (double-click node)
                </Button>
              )}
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
              <div className="graph-tip"><Info size={15}/><p>Click any node for drill-down, or <b>double-click any finding node</b> to see step-by-step how it was found, manual verification steps, probability basis, and breach removal instructions.</p></div>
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
