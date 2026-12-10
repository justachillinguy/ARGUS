import { useState } from 'react'
import { Download, RefreshCw } from 'lucide-react'
import { useConnectivity, useWorkspaceStatusLabel, workspaceMode } from '../lib/connectivity'
import { canRestartLocalBackend, downloadOrShareFile, getPlatformKind, restartLocalBackend } from '../lib/platform'
import { useDomainDnsCapability } from '../lib/runtimeCapabilities'
import { Button } from './ui/Button'
import { Card } from './ui/Card'
import { version as packageVersion } from '../../package.json'

function buildCommit(): string | null {
  const sha = import.meta.env.VITE_BUILD_COMMIT || import.meta.env.VITE_VERCEL_GIT_COMMIT_SHA
  return typeof sha === 'string' && /^[a-f0-9]{7,40}$/.test(sha) ? sha : null
}

export function RuntimeDiagnostics() {
  const label = useWorkspaceStatusLabel()
  const backend = useConnectivity((s) => s.backendStatus)
  const backendVersion = useConnectivity((s) => s.backendVersion)
  const network = useConnectivity((s) => s.networkStatus)
  const dns = useDomainDnsCapability()
  const [restarting, setRestarting] = useState(false)
  const [message, setMessage] = useState('')
  const canRestart = canRestartLocalBackend()
  const version = import.meta.env.VITE_APP_VERSION || packageVersion
  const sha = buildCommit()
  const platform = getPlatformKind()

  const restart = async () => {
    if (restarting || !canRestart) return
    setRestarting(true)
    setMessage('')
    const status = useConnectivity.getState()
    status.setBackendStatus('recovering')
    try {
      await restartLocalBackend()
      // The secure, workspace-scoped refresh token intentionally stays intact.
      window.location.reload()
    } catch {
      const detail = 'The local engine could not restart. Close and reopen ARGUS to retry.'
      status.setBackendStatus('unavailable', detail)
      setMessage(detail)
    } finally {
      setRestarting(false)
    }
  }

  const exportSnapshot = async () => {
    const diagnostic = {
      version, build_commit: sha, platform, workspace_mode: workspaceMode(),
      backend_status: backend, backend_version: backendVersion, network_status: network,
      domain_dns_status: dns.status,
      // Allowlisted fields only: no URL, headers, raw errors, filesystem paths,
      // provider data, auth details or investigation contents are serialized.
    }
    try {
      await downloadOrShareFile(new Blob([JSON.stringify(diagnostic, null, 2)], { type: 'application/json' }), 'argus-runtime-diagnostics.json')
      setMessage('Diagnostics exported.')
    } catch {
      setMessage('ARGUS could not export this diagnostics snapshot.')
    }
  }

  return <Card className="settings-section-card">
    <div className="card-heading"><div><h2>Runtime diagnostics</h2><p>{label}</p></div></div>
    <dl className="runtime-facts">
      <dt>Application</dt><dd>{version} · {platform}</dd>
      <dt>Build commit</dt><dd>{sha || 'Not embedded in this build'}</dd>
      <dt>Backend health</dt><dd>{backend}{backendVersion ? ` · v${backendVersion}` : ''}</dd>
      <dt>Internet</dt><dd>{network}</dd>
      {platform === 'android' && workspaceMode() === 'local' && <><dt>Public DNS lookup</dt><dd>{dns.status.replace(/_/g, ' ')}</dd></>}
    </dl>
    <div className="runtime-actions">
      {canRestart && <Button variant="secondary" disabled={restarting || backend === 'recovering'} onClick={() => void restart()}><RefreshCw size={14}/> {restarting ? 'Restarting…' : 'Restart local engine'}</Button>}
      <Button variant="secondary" onClick={() => void exportSnapshot()}><Download size={14}/> Export diagnostics</Button>
    </div>
    {message && <p role="status">{message}</p>}
  </Card>
}
