import { useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { Globe2, Layers, Maximize2, Flame, MapPin } from 'lucide-react'
import worldCountries from '../data/worldCountries.json'
import { AdminCluster, GeoObservation, HeatmapPoint, MapArea } from '../lib/api'

export type ClusterMode = 'auto' | 'country' | 'region' | 'area'

function scoreColor(level: string, hasContradiction: boolean): { fill: string; stroke: string } {
  if (level === 'weak' || (hasContradiction && level === 'moderate')) {
    return { fill: '#FF3046', stroke: '#FF8A98' }
  }
  if (level === 'moderate') {
    return { fill: '#FF8A2B', stroke: '#FFD15C' }
  }
  if (level === 'strong') {
    return { fill: '#FFD15C', stroke: '#FFF0B4' }
  }
  return { fill: '#FFF0B4', stroke: '#FF3046' }
}

function markerRadiusFromSources(independentSources: number): number {
  const n = Math.max(1, independentSources || 1)
  return Math.min(22, 7 + Math.round(Math.sqrt(n) * 3.8))
}

function supportsCanvas2d(): boolean {
  if (typeof navigator !== 'undefined' && /jsdom/i.test(navigator.userAgent || '')) {
    return false
  }
  try {
    const c = document.createElement('canvas')
    return Boolean(c.getContext && c.getContext('2d'))
  } catch {
    return false
  }
}

function supportsVectorRendering(): boolean {
  return Boolean(L.Browser.svg || (L.Browser.canvas && supportsCanvas2d()))
}

class CanvasHeatmapLayer extends L.Layer {
  private canvas: HTMLCanvasElement | null = null
  private points: HeatmapPoint[] = []

  constructor(points: HeatmapPoint[]) {
    super()
    this.points = points
  }

  setPoints(points: HeatmapPoint[]) {
    this.points = points
    this.redraw()
  }

  onAdd(map: L.Map): this {
    const pane = map.getPane('overlayPane')
    if (!pane) return this
    const canvas = L.DomUtil.create('canvas', 'argus-heatmap-canvas') as HTMLCanvasElement
    canvas.style.pointerEvents = 'none'
    canvas.style.position = 'absolute'
    pane.appendChild(canvas)
    this.canvas = canvas
    map.on('moveend zoomend resize', this.redraw, this)
    this.redraw()
    return this
  }

  onRemove(map: L.Map): this {
    map.off('moveend zoomend resize', this.redraw, this)
    if (this.canvas && this.canvas.parentNode) {
      this.canvas.parentNode.removeChild(this.canvas)
    }
    this.canvas = null
    return this
  }

  redraw = () => {
    const map = this._map
    const canvas = this.canvas
    if (!map || !canvas) return
    const size = map.getSize()
    if (size.x <= 0 || size.y <= 0) return
    const topLeft = map.containerPointToLayerPoint([0, 0])
    L.DomUtil.setPosition(canvas, topLeft)
    canvas.width = size.x
    canvas.height = size.y

    let ctx: CanvasRenderingContext2D | null = null
    try {
      ctx = canvas.getContext('2d')
    } catch {
      return
    }
    if (!ctx) return
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    ctx.globalCompositeOperation = 'lighter'

    const radius = Math.max(22, Math.min(54, map.getZoom() * 4.5 + 16))
    for (const pt of this.points) {
      const cp = map.latLngToContainerPoint([pt.lat, pt.lon])
      const alpha = Math.max(0.18, Math.min(0.82, pt.intensity * 0.78))
      const grad = ctx.createRadialGradient(cp.x, cp.y, 2, cp.x, cp.y, radius)
      if (pt.support_score >= 80) {
        grad.addColorStop(0, `rgba(255, 240, 180, ${alpha})`)
        grad.addColorStop(0.42, `rgba(255, 89, 46, ${alpha * 0.78})`)
        grad.addColorStop(1, 'rgba(255, 48, 70, 0)')
      } else if (pt.support_score >= 60) {
        grad.addColorStop(0, `rgba(255, 209, 92, ${alpha})`)
        grad.addColorStop(0.5, `rgba(255, 170, 50, ${alpha * 0.65})`)
        grad.addColorStop(1, 'rgba(255, 170, 50, 0)')
      } else {
        grad.addColorStop(0, `rgba(255, 48, 70, ${alpha})`)
        grad.addColorStop(0.55, `rgba(255, 89, 46, ${alpha * 0.5})`)
        grad.addColorStop(1, 'rgba(255, 48, 70, 0)')
      }
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.arc(cp.x, cp.y, radius, 0, Math.PI * 2)
      ctx.fill()
    }
  }
}

export function ArgusWorldMap({
  areas,
  clusters,
  heatmapPoints,
  observations,
  selectedAreaId,
  onSelectArea,
  mapConfig,
}: {
  areas: MapArea[]
  clusters: { countries: AdminCluster[]; regions: AdminCluster[]; cities: AdminCluster[] }
  heatmapPoints: HeatmapPoint[]
  observations: GeoObservation[]
  selectedAreaId: string | null
  onSelectArea: (areaId: string) => void
  mapConfig: { tile_url: string; tile_attribution: string; tile_max_zoom: number }
}) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const boundaryLayerRef = useRef<L.GeoJSON | null>(null)
  const heatLayerRef = useRef<CanvasHeatmapLayer | null>(null)
  const markerLayerRef = useRef<L.LayerGroup | null>(null)
  const evidenceLayerRef = useRef<L.LayerGroup | null>(null)

  const [zoomLevel, setZoomLevel] = useState(2)
  const [clusterMode, setClusterMode] = useState<ClusterMode>('auto')
  const [showHeatmap, setShowHeatmap] = useState(true)
  const [showBoundaries, setShowBoundaries] = useState(true)
  const [showEvidencePins, setShowEvidencePins] = useState(false)

  const mappedAreas = useMemo(
    () => areas.filter((a): a is MapArea & { lat: number; lon: number } => a.lat != null && a.lon != null),
    [areas],
  )

  // Initialize Leaflet instance once
  useEffect(() => {
    const el = containerRef.current
    if (!el || mapRef.current) return

    const canvasOk = supportsCanvas2d()
    const hasVectorRenderer = supportsVectorRendering()

    const map = L.map(el, {
      center: [24, 8],
      zoom: 2,
      minZoom: 2,
      maxZoom: Math.min(19, mapConfig.tile_max_zoom || 19),
      worldCopyJump: true,
      zoomControl: true,
      preferCanvas: canvasOk,
    })

    const tileLayer = L.tileLayer(mapConfig.tile_url || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: mapConfig.tile_attribution || '© OpenStreetMap contributors',
      maxZoom: mapConfig.tile_max_zoom || 19,
      className: 'argus-osm-tiles',
    })
    tileLayer.addTo(map)

    if (hasVectorRenderer) {
      const boundaryLayer = L.geoJSON(worldCountries as any, {
        style: () => ({
          color: '#463844',
          weight: 0.9,
          opacity: 0.7,
          fillColor: '#11131A',
          fillOpacity: 0.28,
        }),
      })
      boundaryLayer.addTo(map)
      boundaryLayerRef.current = boundaryLayer

      const heatLayer = new CanvasHeatmapLayer([])
      heatLayer.addTo(map)
      heatLayerRef.current = heatLayer
    }

    const markerLayer = L.layerGroup().addTo(map)
    markerLayerRef.current = markerLayer

    const evidenceLayer = L.layerGroup().addTo(map)
    evidenceLayerRef.current = evidenceLayer

    map.on('zoomend', () => setZoomLevel(map.getZoom()))
    mapRef.current = map

    return () => {
      map.remove()
      mapRef.current = null
      boundaryLayerRef.current = null
      heatLayerRef.current = null
      markerLayerRef.current = null
      evidenceLayerRef.current = null
    }
  }, [mapConfig.tile_attribution, mapConfig.tile_max_zoom, mapConfig.tile_url])

  // Toggle GeoJSON boundaries
  useEffect(() => {
    const map = mapRef.current
    const layer = boundaryLayerRef.current
    if (!map || !layer) return
    if (showBoundaries && !map.hasLayer(layer)) layer.addTo(map)
    if (!showBoundaries && map.hasLayer(layer)) map.removeLayer(layer)
  }, [showBoundaries])

  // Toggle & update heatmap
  useEffect(() => {
    const map = mapRef.current
    const layer = heatLayerRef.current
    if (!map || !layer) return
    layer.setPoints(heatmapPoints)
    if (showHeatmap && !map.hasLayer(layer)) layer.addTo(map)
    if (!showHeatmap && map.hasLayer(layer)) map.removeLayer(layer)
  }, [heatmapPoints, showHeatmap])

  // Auto-fit map when mapped areas change
  useEffect(() => {
    const map = mapRef.current
    if (!map || mappedAreas.length === 0) return
    if (mappedAreas.length === 1) {
      map.setView([mappedAreas[0].lat, mappedAreas[0].lon], 7, { animate: false })
    } else {
      const bounds = L.latLngBounds(mappedAreas.map((a) => [a.lat, a.lon] as [number, number]))
      map.fitBounds(bounds.pad(0.28), { maxZoom: 9, animate: false })
    }
    setZoomLevel(map.getZoom())
  }, [mappedAreas])

  // Render zoom-dependent precision/admin-aware clusters or area markers
  useEffect(() => {
    const map = mapRef.current
    const group = markerLayerRef.current
    if (!map || !group) return
    group.clearLayers()

    const effectiveMode: 'country' | 'region' | 'area' =
      clusterMode !== 'auto'
        ? clusterMode
        : zoomLevel < 4 && clusters.countries.length > 0 && mappedAreas.length > 2
          ? 'country'
          : zoomLevel < 7 && clusters.regions.length > 0 && mappedAreas.length > 3
            ? 'region'
            : 'area'

    const hasVectorRenderer = supportsVectorRendering()

    const makePointLayer = (lat: number, lon: number, opts: L.CircleMarkerOptions) => {
      if (hasVectorRenderer) {
        return L.circleMarker([lat, lon], opts)
      }
      const size = Math.max(12, (opts.radius || 8) * 2)
      return L.marker([lat, lon], {
        icon: L.divIcon({
          className: 'argus-dom-marker',
          iconSize: [size, size],
          html: `<span style="display:block;width:${size}px;height:${size}px;border-radius:50%;background:${opts.fillColor || '#FF3046'};border:2px solid ${opts.color || '#FFF0B4'}"></span>`,
        }),
      })
    }

    if (effectiveMode === 'country' || effectiveMode === 'region') {
      const list = effectiveMode === 'country' ? clusters.countries : clusters.regions
      for (const cl of list) {
        const colors = scoreColor(cl.confidence_level, cl.has_contradiction)
        const radius = markerRadiusFromSources(cl.independent_source_count)
        const circle = makePointLayer(cl.lat, cl.lon, {
          radius: radius + 4,
          color: colors.stroke,
          weight: cl.has_contradiction ? 2.5 : 1.6,
          fillColor: colors.fill,
          fillOpacity: 0.72,
        })
        circle.bindTooltip(
          `<b>${cl.label}</b> (${effectiveMode} cluster)<br/>Areas: ${cl.area_count} · Independent sources: ${cl.independent_source_count}<br/>Top score: ${cl.confidence_label}`,
          { direction: 'top', className: 'argus-map-tooltip' },
        )
        circle.on('click', () => {
          const targetZoom = effectiveMode === 'country' ? 5 : 8
          map.setView([cl.lat, cl.lon], targetZoom, { animate: true })
          if (cl.area_ids[0]) onSelectArea(cl.area_ids[0])
        })
        circle.addTo(group)
      }
      return
    }

    for (const area of mappedAreas) {
      const colors = scoreColor(area.confidence_level, area.has_contradiction)
      const radius = markerRadiusFromSources(area.independent_source_count)
      const isSelected = area.area_id === selectedAreaId

      if (hasVectorRenderer && isSelected && area.accuracy_radius_m) {
        L.circle([area.lat, area.lon], {
          radius: Math.min(area.accuracy_radius_m, 150000),
          color: colors.stroke,
          weight: 1,
          dashArray: '4 4',
          fillColor: colors.fill,
          fillOpacity: 0.1,
        }).addTo(group)
      }

      if (hasVectorRenderer && area.has_contradiction) {
        L.circleMarker([area.lat, area.lon], {
          radius: radius + 5,
          color: '#FF3046',
          weight: 2,
          dashArray: '3 3',
          fillOpacity: 0,
        }).addTo(group)
      }

      const marker = makePointLayer(area.lat, area.lon, {
        radius: isSelected ? radius + 3 : radius,
        color: isSelected ? '#FFF0B4' : colors.stroke,
        weight: isSelected ? 3 : 1.8,
        fillColor: colors.fill,
        fillOpacity: 0.88,
      })
      marker.bindTooltip(
        `<b>${area.label}</b><br/>Support: ${area.confidence_label}<br/>Independent sources: ${area.independent_source_count} · Precision: ${area.precision_level}` +
          (area.has_contradiction ? '<br/><span style="color:#FF8B99">Contradictory signal present</span>' : ''),
        { direction: 'top', className: 'argus-map-tooltip' },
      )
      marker.on('click', () => onSelectArea(area.area_id))
      marker.addTo(group)
    }
  }, [clusterMode, clusters.countries, clusters.regions, mappedAreas, onSelectArea, selectedAreaId, zoomLevel])

  // Render optional individual observation pins
  useEffect(() => {
    const group = evidenceLayerRef.current
    if (!group) return
    group.clearLayers()
    if (!showEvidencePins || !supportsVectorRendering()) return

    for (const obs of observations.slice(0, 400)) {
      if (obs.lat == null || obs.lon == null) continue
      const pinColor = obs.is_contradicted
        ? '#FF3046'
        : obs.is_direct
          ? '#3CD69B'
          : obs.location_role === 'network_approx'
            ? '#60A5FA'
            : '#FFAA32'
      const pin = L.circleMarker([obs.lat, obs.lon], {
        radius: 4.5,
        color: '#07080C',
        weight: 1,
        fillColor: pinColor,
        fillOpacity: 0.92,
      })
      pin.bindTooltip(
        `<b>${obs.source_name}</b><br/>${obs.location_description}<br/>Role: ${obs.location_role_label} · ${obs.is_direct ? 'Direct' : 'Inferred/3rd-party'}`,
        { direction: 'top', className: 'argus-map-tooltip' },
      )
      pin.addTo(group)
    }
  }, [observations, showEvidencePins])

  const fitInvestigation = () => {
    const map = mapRef.current
    if (!map || mappedAreas.length === 0) return
    if (mappedAreas.length === 1) {
      map.setView([mappedAreas[0].lat, mappedAreas[0].lon], 8, { animate: true })
    } else {
      const bounds = L.latLngBounds(mappedAreas.map((a) => [a.lat, a.lon] as [number, number]))
      map.fitBounds(bounds.pad(0.25), { maxZoom: 10, animate: true })
    }
  }

  const resetWorldView = () => {
    mapRef.current?.setView([24, 8], 2, { animate: true })
  }

  return (
    <div className="argus-map-frame">
      <div className="argus-map-toolbar" role="toolbar" aria-label="Map layer and clustering controls">
        <div className="argus-map-btn-group">
          <button type="button" className="graph-tool-btn" onClick={fitInvestigation} disabled={mappedAreas.length === 0}>
            <Maximize2 size={13} /> Fit evidence
          </button>
          <button type="button" className="graph-tool-btn" onClick={resetWorldView}>
            <Globe2 size={13} /> World view
          </button>
          <button
            type="button"
            className={`graph-tool-btn ${showHeatmap ? 'active' : ''}`}
            onClick={() => setShowHeatmap((v) => !v)}
          >
            <Flame size={13} /> Heatmap
          </button>
          <button
            type="button"
            className={`graph-tool-btn ${showEvidencePins ? 'active' : ''}`}
            onClick={() => setShowEvidencePins((v) => !v)}
          >
            <MapPin size={13} /> Evidence pins
          </button>
          <button
            type="button"
            className={`graph-tool-btn ${showBoundaries ? 'active' : ''}`}
            onClick={() => setShowBoundaries((v) => !v)}
          >
            <Layers size={13} /> Boundaries
          </button>
        </div>
        <div className="layout-pills" role="group" aria-label="Cluster level">
          {(['auto', 'country', 'region', 'area'] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              className={clusterMode === mode ? 'active' : ''}
              onClick={() => setClusterMode(mode)}
            >
              {mode === 'auto' ? `Auto (z${zoomLevel})` : mode}
            </button>
          ))}
        </div>
      </div>

      <div ref={containerRef} className="argus-leaflet-canvas" aria-label="ARGUS Geospatial Intelligence Map" />

      <div className="argus-map-legend" aria-label="Map legend">
        <span className="legend-title">EVIDENCE SUPPORT</span>
        <span className="legend-item"><i style={{ background: '#FF3046' }} /> Weak / Conflicted (0–29)</span>
        <span className="legend-item"><i style={{ background: '#FF8A2B' }} /> Moderate (30–59)</span>
        <span className="legend-item"><i style={{ background: '#FFD15C' }} /> Strong (60–79)</span>
        <span className="legend-item"><i style={{ background: '#FFF0B4', border: '2px solid #FF3046' }} /> Very strong (80–100)</span>
        <span className="legend-note">Circle size = independent sources · Heuristic support score</span>
      </div>
    </div>
  )
}
