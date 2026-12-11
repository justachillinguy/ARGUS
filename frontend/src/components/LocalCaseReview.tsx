import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useScopedCaseCapability } from '../lib/runtimeCapabilities'
import { Button } from './ui/Button'
import { Card } from './ui/Card'

type Review = {
  facts: Record<string, string | number | boolean | null>
  case_counts?: Record<string, number>
  limitation?: string
}

export function LocalCaseReview({ caseId, targetType, action = 'review', onSaved }: {
  caseId: number
  targetType: string
  action?: 'review' | 'routing'
  onSaved: () => void
}) {
  const isRouting = action === 'routing'
  const capability = useScopedCaseCapability(isRouting ? 'public_routing' : 'case_review', targetType)
  const [authorized, setAuthorized] = useState(false)
  const [result, setResult] = useState<Review | null>(null)
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => { pending.current?.abort(); pending.current = null }, [])

  const review = async () => {
    if (pending.current || capability.status !== 'available' || (isRouting && !authorized)) return
    const controller = new AbortController()
    pending.current = controller
    setRunning(true)
    setError('')
    setResult(null)
    try {
      const data = await api<Review>(`/api/v1/runtime/cases/${caseId}/${action}`, {
        method: 'POST', signal: controller.signal, body: isRouting ? JSON.stringify({ authorized: true }) : undefined,
      })
      if (!controller.signal.aborted) {
        setResult(data)
        onSaved()
      }
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'The local action did not complete.')
    } finally {
      if (pending.current === controller) {
        pending.current = null
        setRunning(false)
      }
    }
  }

  return <Card className="settings-section-card">
    <div className="card-heading">
      <div>
        <h2>{isRouting ? 'Public routing lookup' : 'On-device case review'}</h2>
        <p>{isRouting
          ? 'RIPEstat receives the public IP address or ASN only. ARGUS does not connect to the target or scan it.'
          : 'Check the supplied target and summarize the material already in this case. This works offline and does not search for new sources.'}</p>
      </div>
      <Button variant="secondary" disabled={running || capability.status !== 'available' || (isRouting && !authorized)} onClick={() => void review()}>
        {running ? 'Working…' : isRouting ? 'Look up routing data' : 'Review case data'}
      </Button>
    </div>
    {isRouting && <label className="row-actions">
      <input type="checkbox" checked={authorized} onChange={(event) => setAuthorized(event.target.checked)} />
      I am authorized to look up this resource.
    </label>}
    {capability.reason && <p role="status">{capability.reason}</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {result && <div role="status">
      <p>{isRouting ? 'RIPEstat result saved to evidence.' : 'Review saved to evidence.'} {result.limitation}</p>
      <ul>{[...Object.entries(result.facts), ...Object.entries(result.case_counts || {})].map(([key, value]) => (
        <li key={key}><strong>{key}:</strong> <span style={{ overflowWrap: 'anywhere' }}>{typeof value === 'boolean' ? value ? 'Yes' : 'No' : value ?? 'Unknown'}</span></li>
      ))}</ul>
    </div>}
  </Card>
}
