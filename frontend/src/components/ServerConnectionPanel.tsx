import { useState } from 'react'
import { CheckCircle2, Globe2, Laptop, RefreshCw, Server, ShieldAlert } from 'lucide-react'
import {
  getApiBase,
  getPlatformKind,
  getServerConfig,
  isLoopbackHost,
  OperatingMode,
  setServerConfig,
  testServerConnection,
  validateServerUrl,
} from '../lib/platform'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { Badge } from './ui/Badge'

type Props = {
  compact?: boolean
  onChanged?: () => void
}

export function ServerConnectionPanel({ compact = false, onChanged }: Props) {
  const platform = getPlatformKind()
  const initial = getServerConfig()
  const [mode, setMode] = useState<OperatingMode>(initial.mode)
  const [serverUrl, setServerUrl] = useState(initial.serverUrl || (platform === 'android' ? 'http://127.0.0.1:8000' : ''))
  const [allowInsecureLan, setAllowInsecureLan] = useState(initial.allowInsecureLan)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<{ ok: boolean; text: string } | null>(null)
  const [validationError, setValidationError] = useState('')
  const [savedNotice, setSavedNotice] = useState('')

  const effectiveTarget = mode === 'server'
    ? serverUrl
    : (platform === 'web' ? (getApiBase() || window.location.origin) : getApiBase())

  const runTest = async () => {
    setValidationError('')
    setSavedNotice('')
    let target = effectiveTarget
    if (mode === 'server' || platform === 'android') {
      const check = validateServerUrl(serverUrl, allowInsecureLan)
      if (!check.valid) {
        setValidationError(check.error || 'Invalid server URL')
        return
      }
      target = check.normalized
    }
    setTesting(true)
    const res = await testServerConnection(target)
    setTesting(false)
    setTestResult({ ok: res.ok, text: res.statusText })
  }

  const saveConfig = () => {
    setValidationError('')
    setSavedNotice('')
    let nextMode: OperatingMode = mode
    let normalizedUrl = serverUrl.trim()
    if (nextMode === 'local' && platform === 'android' && !normalizedUrl) {
      normalizedUrl = 'http://127.0.0.1:8000'
      setServerUrl(normalizedUrl)
    }
    if (nextMode === 'server' || (platform === 'android' && normalizedUrl)) {
      const check = validateServerUrl(normalizedUrl, allowInsecureLan)
      if (!check.valid) {
        setValidationError(check.error || 'Invalid server URL')
        return
      }
      normalizedUrl = check.normalized
      setServerUrl(normalizedUrl)
      if (nextMode === 'local' && platform === 'android') {
        try {
          if (!isLoopbackHost(new URL(normalizedUrl).hostname)) {
            nextMode = 'server'
            setMode('server')
          }
        } catch {
          // Keep local mode if URL parsing fails
        }
      }
    }
    setServerConfig({ mode: nextMode, serverUrl: normalizedUrl, allowInsecureLan })
    setSavedNotice(
      nextMode === 'server'
        ? 'Connected server endpoint saved. Accounts and investigations belong to that backend instance.'
        : 'Local workspace mode saved.',
    )
    onChanged?.()
  }

  return (
    <div className={compact ? 'server-panel server-panel-compact' : 'server-panel'}>
      <div className="server-mode-pills" role="group" aria-label="Backend operating mode">
        <button
          type="button"
          className={mode === 'local' ? 'active' : ''}
          onClick={() => {
            setMode('local')
            if (platform === 'android') {
              try {
                if (!serverUrl.trim() || !isLoopbackHost(new URL(serverUrl.trim()).hostname)) {
                  setServerUrl('http://127.0.0.1:8000')
                }
              } catch {
                setServerUrl('http://127.0.0.1:8000')
              }
            }
            setValidationError('')
            setTestResult(null)
          }}
        >
          <Laptop size={14} /> Local workspace
        </button>
        <button
          type="button"
          className={mode === 'server' ? 'active' : ''}
          onClick={() => {
            setMode('server')
            if (serverUrl.trim() === 'http://127.0.0.1:8000') {
              setServerUrl('')
            }
            setValidationError('')
            setTestResult(null)
          }}
        >
          <Server size={14} /> Connected server
        </button>
      </div>

      <p className="server-mode-note">
        {mode === 'local'
          ? (platform === 'windows'
              ? 'Starts ARGUS’s bundled local backend on 127.0.0.1 and stores investigations in your Windows application data directory.'
              : platform === 'android'
                ? 'Connects to a local Termux or loopback ARGUS instance on this device (default 127.0.0.1:8000), or switch to Connected server for a remote host.'
                : 'Uses the local or same-origin ARGUS backend. Investigations and accounts are stored in that backend’s database.')
          : 'Connects to your own ARGUS deployment or hosted backend. Accounts belong to the backend where they are registered; switching servers changes workspaces without moving local data.'}
      </p>

      {(mode === 'server' || platform === 'android') && (
        <div className="server-url-fields">
          <label>
            ARGUS backend URL
            <Input
              type="url"
              value={serverUrl}
              onChange={(e) => setServerUrl(e.target.value)}
              placeholder={platform === 'android' ? 'https://argus.example.org or http://10.0.2.2:8000' : 'https://argus.example.org'}
            />
          </label>
          <label className="consent-line">
            <input
              type="checkbox"
              checked={allowInsecureLan}
              onChange={(e) => setAllowInsecureLan(e.target.checked)}
            />
            <span>Allow HTTP on a trusted local network (development/LAN only; remote connections require HTTPS)</span>
          </label>
        </div>
      )}

      {validationError && <div className="error-message" role="alert">{validationError}</div>}
      {savedNotice && <div className="success-message">{savedNotice}</div>}
      {testResult && (
        <div className={testResult.ok ? 'success-message server-test-status' : 'error-message server-test-status'}>
          {testResult.ok ? <CheckCircle2 size={14} /> : <ShieldAlert size={14} />}
          <span>{testResult.text}</span>
          <Badge className={testResult.ok ? 'status-completed' : 'status-failed'}>
            {testResult.ok ? 'Reachable' : 'Unavailable'}
          </Badge>
        </div>
      )}

      <div className="row-actions">
        <Button type="button" size="sm" variant="secondary" onClick={runTest} disabled={testing}>
          <RefreshCw size={13} /> {testing ? 'Testing...' : 'Test connection'}
        </Button>
        <Button type="button" size="sm" onClick={saveConfig}>
          <Globe2 size={13} /> Apply endpoint
        </Button>
      </div>
    </div>
  )
}
