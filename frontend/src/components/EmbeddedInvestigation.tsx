import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../store/auth'
import { api } from '../lib/api'
import { useConnectivity } from '../lib/connectivity'
import { activeEmbeddedJob, type EmbeddedJob, publicSourceDescription, startEmbeddedJob, useEmbeddedWorker } from '../lib/embeddedJobs'
import { Button } from './ui/Button'
import { Card } from './ui/Card'

const statusLabels: Record<EmbeddedJob['status'], string> = {
  created: 'Created', queued: 'Queued', running: 'Running', recovering: 'Recovering',
  completed: 'Completed', partially_completed: 'Partially completed', failed: 'Failed', cancelled: 'Cancelled',
}
const reasonLabels: Record<string, string> = {
  not_started: 'No run has been started.',
  waiting_for_worker: 'Waiting for the local worker to pick up this run.',
  provider_unavailable: 'The public source could not be reached.',
  provider_timeout: 'The public source timed out.',
  interrupted: 'The app closed during this run. Work resumes from the last saved step.',
  cancelling: 'Stopping after the current step. Saved evidence stays in this case.',
  cancelled: 'No more steps will run. Saved evidence stays in this case.',
  partial_source: 'The public source returned only part of the requested data.',
  rate_limited: 'The source or local request limit was reached. Try again later.',
  registry_unavailable: 'The address has no supported public registry endpoint in the IANA directory.',
  provider_rate_limited: 'The public source rate limit was reached. Try again later.',
  invalid_provider_response: 'The public source returned data ARGUS could not verify.',
  invalid_target: 'That input is not valid for this source.',
  not_found: 'No organization was found at this source.',
  no_exact_match: 'No uniquely matched public organization record was returned.',
  ambiguous_match: 'More than one organization matched. Try its exact registry name.',
  query_too_broad: 'The source returned too many matches to verify uniqueness.',
  invalid_response: 'The public source returned data ARGUS could not verify.',
  target_unavailable: 'The target or an uploaded file could not be processed.',
  case_changed: 'The case changed or is no longer available. Start a new run.',
  local_busy: 'Another local action was using this case.',
  step_failed: 'A step failed. Open Planner & Evidence for its outcome.',
}

export function EmbeddedInvestigation({ caseId, target, targetType, autoStartError, onViewEvidence }: {
  caseId: number
  target: string
  targetType: string
  autoStartError?: string
  onViewEvidence?: () => void
}) {
  const account = useAuth((state) => state.user?.id)
  const worker = useEmbeddedWorker()
  const backend = useConnectivity((s) => s.backendStatus)
  const network = useConnectivity((s) => s.networkStatus)
  const queryClient = useQueryClient()
  const key = ['embedded-job', account, caseId] as const
  const [launchError, setLaunchError] = useState(autoStartError || '')

  const job = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api<EmbeddedJob>(`/api/v1/runtime/cases/${caseId}/job`, { signal }),
    enabled: worker.isSuccess && backend === 'ready',
    networkMode: 'always',
    retry: false,
    refetchInterval: (query) => activeEmbeddedJob(query.state.data?.status) ? 1600 : false,
  })
  const status = job.data?.status
  const steps = job.data?.completed_steps
  useEffect(() => {
    if (!status || status === 'created') return
    for (const queryKey of [['investigation', caseId], ['investigations'], ['dashboard']]) {
      void queryClient.invalidateQueries({ queryKey })
    }
  }, [status, steps, queryClient, caseId])

  const start = useMutation({
    mutationFn: (publicSources: boolean) => startEmbeddedJob(caseId, publicSources),
    networkMode: 'always',
    onSuccess: (value) => { setLaunchError(''); queryClient.setQueryData(key, value) },
  })
  const cancel = useMutation({
    mutationFn: () => api<EmbeddedJob>(`/api/v1/runtime/cases/${caseId}/job/cancel`, { method: 'POST' }),
    networkMode: 'always',
    onSuccess: (value) => queryClient.setQueryData(key, value),
  })
  const sources = worker.data?.public_targets.includes(targetType) ? publicSourceDescription(targetType, target) : ''
  const active = activeEmbeddedJob(status)
  const unavailable = worker.data?.worker !== 'ready' || worker.data?.database !== 'ready'
    || backend !== 'ready' || job.isError || !job.data || start.isPending
  const reason = job.data?.reason ? reasonLabels[job.data.reason] || 'This run needs attention.' : ''

  return <Card className="settings-section-card">
    <div className="card-heading">
      <div>
        <h2>Local investigation</h2>
        <p>{sources || (worker.isSuccess
          ? 'No live lookup is available for this target type or format. Offline review checks the supplied target and saved evidence.'
          : 'Checking which steps the local engine can run.')}</p>
      </div>
      {!active && sources && <Button disabled={unavailable || network === 'offline'} onClick={() => start.mutate(true)}>
        {start.isPending && start.variables ? 'Queuing…' : 'Run all supported steps'}
      </Button>}
      {!active && <Button variant="secondary" disabled={unavailable} onClick={() => start.mutate(false)}>
        {start.isPending && !start.variables ? 'Queuing…' : 'Review offline only'}
      </Button>}
      {active && <Button variant="danger" disabled={!job.data?.can_cancel || backend !== 'ready' || cancel.isPending}
        onClick={() => cancel.mutate()}>Cancel run</Button>}
    </div>
    {sources && !active && network === 'offline' &&
      <p>Connect to the internet to run the public lookups. Offline review does not collect new data.</p>}
    {sources && !active && (network === 'limited' || network === 'checking') &&
      <p>Internet access is not confirmed. You can try the public lookups; any failures will appear in the run.</p>}
    {worker.data?.worker === 'recovering' && <p role="status">The investigation worker is recovering its database connection.</p>}
    {worker.data?.worker === 'unavailable' && <p role="alert">The investigation worker is unavailable. Restart the local engine in Settings.</p>}
    {(worker.isError || job.isError) && <p role="alert">The app could not read local investigation status. Check the engine in Settings.</p>}
    {(start.error || cancel.error || launchError) && <p className="form-error" role="alert">{start.error?.message || cancel.error?.message || launchError}</p>}
    {job.data && status && <div role="status">
      <strong>{statusLabels[status]}</strong>{job.data.step && <> · {job.data.step}</>}
      {job.data.total_steps > 0 && <p>{(job.data.includes_public_sources ?? job.data.total_steps > 1)
        ? 'Local review and public lookups' : 'Offline review only. No public lookup was queued.'}</p>}
      {job.data.total_steps > 0 && <p>{job.data.completed_steps} of {job.data.total_steps} steps processed · {job.data.saved_steps} saved to Evidence</p>}
      {reason && <p>{reason}{status === 'recovering' && job.data.reason !== 'interrupted' && ' One retry is scheduled.'}</p>}
    </div>}
    {!!job.data?.saved_steps && onViewEvidence && <Button variant="secondary" onClick={onViewEvidence}>View saved evidence</Button>}
  </Card>
}
