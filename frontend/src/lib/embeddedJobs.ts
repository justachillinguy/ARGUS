import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../store/auth'
import { api } from './api'
import { useConnectivity } from './connectivity'
import { usesEmbeddedAndroidBackend } from './platform'

export type EmbeddedJob = {
  status: 'created' | 'queued' | 'running' | 'recovering' | 'completed' | 'partially_completed' | 'failed' | 'cancelled'
  completed_steps: number
  total_steps: number
  saved_steps: number
  includes_public_sources?: boolean
  step: string | null
  reason: string
  can_cancel: boolean
}

export type EmbeddedWorker = {
  worker: 'ready' | 'recovering' | 'unavailable'
  database: 'ready' | 'unavailable'
  counts: Record<string, number | undefined>
  public_targets: string[]
}

export const activeEmbeddedJob = (status?: string) =>
  status === 'queued' || status === 'running' || status === 'recovering'

export function useEmbeddedWorker() {
  const account = useAuth((state) => state.user?.id)
  const backend = useConnectivity((s) => s.backendStatus)
  return useQuery({
    queryKey: ['embedded-worker', account],
    queryFn: ({ signal }) => api<EmbeddedWorker>('/api/v1/runtime/worker', { signal }),
    enabled: usesEmbeddedAndroidBackend() && backend === 'ready' && account !== undefined,
    networkMode: 'always',
    staleTime: 15_000,
    refetchInterval: (query) => query.state.data?.worker === 'recovering' ? 3500 : 20_000,
    retry: false,
  })
}

export const startEmbeddedJob = (id: number, publicSources: boolean) => api<EmbeddedJob>(`/api/v1/runtime/cases/${id}/job`, {
  method: 'POST', body: JSON.stringify({ include_public_sources: publicSources }),
})

export function publicSourceDescription(type: string, target: string) {
  switch (type) {
    case 'domain': return 'Cloudflare and the Internet Archive receive the domain for DNS records and a public homepage capture check.'
    case 'url': return 'Cloudflare and the Internet Archive receive only the hostname. ARGUS does not open the URL or share its path or query.'
    case 'ip': case 'asn': return 'RIPEstat receives the public IP address or ASN. ARGUS does not contact the target.'
    case 'organization': return target.trim().toLowerCase().startsWith('github:')
      ? 'GitHub receives the organization slug. Only organization metadata is saved.'
      : 'The Research Organization Registry receives the organization name. ARGUS saves only a unique exact match.'
    default: return ''
  }
}
