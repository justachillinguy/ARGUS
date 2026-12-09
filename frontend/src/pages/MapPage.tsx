import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, GitFork, MapPin } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, Investigation } from '../lib/api'
import { Card } from '../components/ui/Card'
import { EmptyState } from '../components/EmptyState'
import { MapIntelligenceWorkspace } from '../components/MapIntelligenceWorkspace'

export function MapPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data: list } = useQuery({
    queryKey: ['investigations'],
    queryFn: () => api<{ items: Investigation[] }>('/api/v1/investigations'),
  })

  const investigationId = id || (list?.items?.[0]?.id ? String(list.items[0].id) : '')
  const selectedInv = (list?.items || []).find((item) => String(item.id) === investigationId)

  return (
    <div className="page-stack">
      <div className="graph-topbar">
        <div className="graph-title-group">
          <Link to={investigationId ? `/investigations/${investigationId}` : '/investigations'} className="back-link">
            <ArrowLeft size={15} /> {investigationId ? 'Workspace' : 'Investigations'}
          </Link>
          <h1>Map Intelligence</h1>
          {selectedInv && (
            <span className="muted" style={{ fontSize: '12px' }}>
              {selectedInv.title} · <code className="mono">{selectedInv.target}</code>
            </span>
          )}
        </div>
        <div className="graph-actions-bar">
          {list?.items && list.items.length > 0 && (
            <label className="graph-select">
              <span>Investigation</span>
              <select
                value={investigationId}
                onChange={(e) => navigate(`/investigations/${e.target.value}/map`)}
                aria-label="Select investigation for Map Intelligence"
              >
                {list.items.map((item) => (
                  <option key={item.id} value={item.id}>{item.title} ({item.target})</option>
                ))}
              </select>
            </label>
          )}
          {investigationId && (
            <Link className="btn btn-secondary" to={`/investigations/${investigationId}/graph`}>
              <GitFork size={14} /> Graph 2.0
            </Link>
          )}
        </div>
      </div>

      {!investigationId ? (
        <Card>
          <EmptyState
            icon={<MapPin size={24} />}
            title="No investigations yet"
            description="Create an investigation and run collection to visualize geographic evidence on the Map Intelligence console."
            action={<Link className="text-link" to="/investigations?new=1">Create investigation</Link>}
          />
        </Card>
      ) : (
        <MapIntelligenceWorkspace investigationId={Number(investigationId)} />
      )}
    </div>
  )
}
