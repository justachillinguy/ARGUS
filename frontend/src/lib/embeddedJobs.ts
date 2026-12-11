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
    case 'domain': return 'Cloudflare, the Internet Archive, Google and XposedOrNot receive the hostname for DNS, archive availability, published Android App Links and public service breach history (not individual account exposure). For .com, .net and .org, the registry also receives the registered domain.'
    case 'url': return 'Cloudflare, the Internet Archive, Google and XposedOrNot receive only the hostname for DNS, archive availability, published Android App Links and public service breach history; for .com, .net and .org the registry gets the registered domain. ARGUS never opens the URL or sends its path or query.'
    case 'ip': return 'RIPEstat and the relevant public IP registry receive the address. ARGUS does not contact the target.'
    case 'asn': return 'RIPEstat receives the public ASN. ARGUS does not contact the target.'
    case 'email': return 'Cloudflare receives the domain only to check MX, SPF and DMARC. The mailbox is not sent.'
    case 'hash': return /^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{40})$/.test(target.trim())
      ? 'CIRCL receives the MD5 or SHA-1 hash only. No file is sent and matches are not safety verdicts.' : ''
    case 'crypto': {
      const address = target.trim()
      const valid = /^[13][1-9A-HJ-NP-Za-km-z]{25,34}$/.test(address)
        || (/^bc1[ac-hj-np-z02-9]{11,71}$/i.test(address)
          && (address === address.toLowerCase() || address === address.toUpperCase()))
      return valid ? 'Blockstream receives the Bitcoin mainnet address for public confirmed totals. No counterparty lookup.' : ''
    }
    case 'organization':
      if (target.trim().toLowerCase().startsWith('appstore:')) {
        return /^appstore:[1-9][0-9]{2,11}$/i.test(target.trim())
          ? 'Apple receives only the numeric app ID. ARGUS saves public listing metadata from the US App Store.' : ''
      }
      return target.trim().toLowerCase().startsWith('github:')
        ? 'GitHub receives the explicit organization slug or owner/repository. Only public metadata is saved.'
        : 'The Research Organization Registry receives the organization name. ARGUS saves only a unique exact match.'
    default: return ''
  }
}
