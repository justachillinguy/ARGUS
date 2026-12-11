import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../store/auth'
import { api } from './api'
import { type CapabilityStatus, useConnectivity } from './connectivity'
import { usesEmbeddedAndroidBackend } from './platform'

type Capability = {
  status: CapabilityStatus
  reason?: string
  targets?: string[]
}

type Registry = {
  capabilities: Record<string, Capability | undefined>
}

const unavailableExecution: Capability = {
  status: 'unsupported_platform',
  reason: 'Automated collection is not available in the embedded Android engine.',
}

export function canRunExistingInvestigation(): boolean {
  // Native Android can expose individual reviewed endpoints. The existing
  // general-purpose runner is never unlocked by a network event or registry data.
  return !usesEmbeddedAndroidBackend()
}

export function useRuntimeCapabilities() {
  const accountId = useAuth((state) => state.user?.id)
  const backend = useConnectivity((s) => s.backendStatus)
  return useQuery({
    queryKey: ['runtime-capabilities', accountId],
    queryFn: ({ signal }) => api<Registry>('/api/v1/runtime/capabilities', { signal }),
    enabled: usesEmbeddedAndroidBackend() && backend === 'ready' && accountId !== undefined,
    staleTime: 60_000,
    networkMode: 'always',
    retry: false,
  })
}

export function useDomainDnsCapability(feature: "domain_dns" | "domain_case_run" | "url_case_dns" = "domain_dns"): Capability {
  const backend = useConnectivity((s) => s.backendStatus)
  const network = useConnectivity((s) => s.networkStatus)
  const query = useRuntimeCapabilities()
  if (!usesEmbeddedAndroidBackend()) {
    return { status: 'unsupported_platform', reason: 'This lookup belongs to the embedded Android engine.' }
  }
  if (backend !== 'ready') {
    return { status: 'temporarily_unavailable', reason: 'The local backend is not ready.' }
  }
  if (query.isError || !query.data) {
    return { status: 'temporarily_unavailable', reason: 'Waiting for the local backend to confirm DNS support.' }
  }
  const cap = query.data.capabilities?.[feature]
  if (cap?.status !== 'available') {
    return cap || { status: 'unsupported_platform', reason: 'This backend does not support this DNS action.' }
  }
  if (network !== 'online') {
    return {
      status: 'requires_internet',
      reason: network === 'limited' ? 'Limited connectivity. Complete the Wi-Fi sign-in or switch networks.'
        : network === 'checking' ? 'Checking device internet connectivity.'
          : 'Connect to the internet to look up public DNS records.',
    }
  }
  return cap
}

export function useInvestigationExecutionCapability(): Capability {
  const query = useRuntimeCapabilities()
  if (canRunExistingInvestigation()) return { status: 'available' }
  const capability = query.data?.capabilities?.investigation_execution
  return {
    ...unavailableExecution,
    reason: capability?.status === 'unsupported_platform' && capability.reason
      ? capability.reason : unavailableExecution.reason,
  }
}

export function useScopedCaseCapability(feature: 'case_review' | 'public_routing', target: string): Capability {
  const backend = useConnectivity((s) => s.backendStatus)
  const network = useConnectivity((s) => s.networkStatus)
  const query = useRuntimeCapabilities()
  if (!usesEmbeddedAndroidBackend()) {
    return { status: 'unsupported_platform', reason: 'This action belongs to the embedded Android engine.' }
  }
  if (backend !== 'ready' || query.isPending) {
    return { status: 'temporarily_unavailable', reason: 'Waiting for the local backend.' }
  }
  if (query.isError) {
    return { status: 'temporarily_unavailable', reason: 'The local backend could not confirm support for this action.' }
  }
  const cap = query.data?.capabilities[feature]
  if (cap?.status !== 'available' || !cap.targets?.includes(target)) {
    return { status: 'unsupported_platform', reason: 'This installed backend does not support this action for the case type.' }
  }
  if (feature === 'public_routing' && network !== 'online') {
    return { status: 'requires_internet', reason: network === 'limited' ? 'Limited connectivity. Complete Wi-Fi sign-in or switch networks.'
      : network === 'checking' ? 'Checking device internet connectivity.' : 'Connect to the internet to look up public routing data.' }
  }
  return cap
}
