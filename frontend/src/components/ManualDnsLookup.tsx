import { useEffect, useRef, useState } from 'react'
import { Globe2 } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useDomainDnsCapability } from '../lib/runtimeCapabilities'
import { api } from '../lib/api'
import { Button } from './ui/Button'
import { Card } from './ui/Card'

type DnsResult = {
  domain: string
  records: Array<{ type: 'A' | 'AAAA' | 'MX' | 'TXT'; value: string }>
  errors?: Record<string, string>
  observed_at: string
}

export function ManualDnsLookup({ domain, investigationId }: { domain: string; investigationId?: number }) {
  const capability = useDomainDnsCapability()
  const caseDns = useDomainDnsCapability('case_dns')
  const queryClient = useQueryClient()
  const [result, setResult] = useState<DnsResult | null>(null)
  const [saved, setSaved] = useState(false)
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

  useEffect(() => {
    if (capability.status !== 'available') pending.current?.abort()
  }, [capability.status])

  const run = async (save = false) => {
    if (pending.current || capability.status !== 'available' ||
        (save && (!investigationId || caseDns.status !== 'available'))) return
    const controller = new AbortController()
    pending.current = controller
    setRunning(true)
    setResult(null)
    setError('')
    try {
      const path = save ? `/api/v1/runtime/investigations/${investigationId}/dns` : '/api/v1/runtime/dns-lookup'
      const response = await api<DnsResult>(path, {
        method: 'POST',
        body: save ? undefined : JSON.stringify({ domain }),
        signal: controller.signal,
      })
      if (!controller.signal.aborted) {
        setResult(response)
        setSaved(save)
      }
      if (save) {
        await queryClient.invalidateQueries({ queryKey: ['investigation', investigationId] })
        await queryClient.invalidateQueries({ queryKey: ['investigations'] })
        await queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      }
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'The DNS lookup failed.')
    } finally {
      if (pending.current === controller) {
        pending.current = null
        setRunning(false)
      }
    }
  }

  return <Card className="settings-section-card dns-lookup-card">
    <div className="card-heading">
      <div>
        <h2>Public DNS lookup</h2>
        <p>Query Cloudflare for the A, AAAA, MX and TXT records of <strong>{domain}</strong>.</p>
      </div>
    </div>
    <div className="runtime-actions" aria-label="DNS actions">
      <Button variant="secondary" disabled={running || capability.status !== 'available'} onClick={() => void run()}><Globe2 size={15}/> Look up DNS</Button>
      {investigationId && caseDns.status !== 'unsupported_platform' && <Button variant="secondary" disabled={running || caseDns.status !== 'available'} onClick={() => void run(true)}>Collect DNS evidence</Button>}
    </div>
    {running && <p role="status">Querying Cloudflare DNS…</p>}
    {capability.status !== 'available' && <p role="status">{capability.reason}</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {result && <div role="status">
      <p>{saved ? 'Saved to case evidence' : 'Preview'} · {new Date(result.observed_at).toLocaleString()}</p>
      {result.records?.length ? <ul>
        {result.records.map((record, i) => <li key={i}><strong>{record.type}</strong> <code className="mono" style={{ overflowWrap: 'anywhere' }}>{record.value}</code></li>)}
      </ul> : <p>{Object.keys(result.errors || {}).length ? "No records from the completed queries." : "No A, AAAA, MX or TXT records returned."}</p>}
      {Object.entries(result.errors || {}).map(([kind, code]) => <p key={kind}>{kind}: {failureText[code] || "Query did not complete"}</p>)}
    </div>}
  </Card>
}
