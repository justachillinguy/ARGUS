import { useEffect, useRef, useState } from 'react'
import { Globe2 } from 'lucide-react'
import { useDomainDnsCapability } from '../lib/runtimeCapabilities'
import { api } from '../lib/api'
import { Button } from './ui/Button'
import { Card } from './ui/Card'

type DnsResult = {
  domain: string
  records: Array<{ type: 'A' | 'AAAA' | 'MX' | 'TXT'; value: string }>
  errors?: Record<string, string>
  observed_at: string
  evidence_id?: number
}

export function ManualDnsLookup({ domain, caseId, targetType = 'domain', onSettled }: {
  domain: string
  caseId: number
  targetType?: 'domain' | 'url'
  onSettled: () => void
}) {
  const capability = useDomainDnsCapability(targetType === 'url' ? 'url_case_dns' : 'domain_case_run')
  const [authorized, setAuthorized] = useState(false)
  const [result, setResult] = useState<DnsResult | null>(null)
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)
  const failureText: Record<string, string> = {
    dns_failure: 'DNS resolution failed',
    tls_failure: 'Secure connection failed',
    provider_rate_limited: 'Provider rate limit reached',
    provider_timeout: 'Provider timed out',
    provider_unavailable: 'Provider unavailable',
    invalid_provider_response: 'Invalid provider response',
  }
  const pending = useRef<AbortController | null>(null)

  useEffect(() => () => {
    pending.current?.abort()
    pending.current = null
  }, [])

  const run = async () => {
    if (pending.current || !authorized || capability.status !== 'available') return
    const controller = new AbortController()
    pending.current = controller
    setRunning(true)
    setResult(null)
    setError('')
    try {
      const response = await api<DnsResult>(`/api/v1/runtime/${targetType}-cases/${caseId}/run`, {
        method: 'POST',
        body: JSON.stringify({ authorized: true }),
        signal: controller.signal,
      })
      if (!controller.signal.aborted) setResult(response)
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'The DNS lookup failed.')
    } finally {
      if (pending.current === controller) {
        pending.current = null
        setRunning(false)
        onSettled()
      }
    }
  }

  return <Card className="settings-section-card">
    <div className="card-heading">
      <div>
        <h2>{targetType === 'url' ? 'Public DNS for this URL' : 'Local domain investigation'}</h2>
        <p>{targetType === 'url' ? 'Check only the hostname of this URL. ARGUS does not open the URL or send its path or query.' :
          <>Check public A, AAAA, MX and TXT records for <strong>{domain}</strong>.</>} Cloudflare receives the hostname and record types only. Results are saved in this case.</p>
      </div>
      <Button variant="secondary" disabled={running || !authorized || capability.status !== 'available'} onClick={() => void run()}><Globe2 size={15}/> {running ? 'Checking public DNS…' : targetType === 'url' ? 'Run hostname check' : 'Run domain check'}</Button>
    </div>
    <label className="row-actions">
      <input type="checkbox" checked={authorized} onChange={(event) => setAuthorized(event.target.checked)} />
      {targetType === 'url' ? 'I own this hostname or am authorized to assess it.' : 'I own this domain or am authorized to assess it.'}
    </label>
    {running && <p role="status">Waiting for the DNS provider. You can reopen this case to see evidence saved by a completed request.</p>}
    {capability.status !== 'available' && <p role="status">{capability.reason}</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {result && <div role="status">
      <p>{result.evidence_id ? "Saved to case · " : ""}Cloudflare DNS · {new Date(result.observed_at).toLocaleString()}</p>
      {result.records?.length ? <ul>
        {result.records.map((record, i) => <li key={i}><strong>{record.type}</strong> <code className="mono" style={{ overflowWrap: 'anywhere' }}>{record.value}</code></li>)}
      </ul> : <p>{Object.keys(result.errors || {}).length ? "No records from the completed queries." : "No A, AAAA, MX or TXT records returned."}</p>}
      {Object.entries(result.errors || {}).map(([kind, code]) => <p key={kind}>{kind}: {failureText[code] || "Query did not complete"}</p>)}
    </div>}
  </Card>
}
