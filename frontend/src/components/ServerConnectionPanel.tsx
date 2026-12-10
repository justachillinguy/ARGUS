import { useState } from 'react'
import { CheckCircle2, Globe2, Laptop, RefreshCw, Server, ShieldAlert } from 'lucide-react'
import {
  getApiBase,
  getPlatformKind,
  getServerConfig,
  ensureAndroidLocalBackend,
  hasEmbeddedAndroidBackend,
  OperatingMode,
  setCsrfToken,
  setServerConfig,
  testServerConnection,
  validateServerUrl,
} from '../lib/platform'
import { setToken } from '../lib/api'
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
  const [serverUrl, setServerUrl] = useState(initial.serverUrl)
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
    setTesting(true)
    try {
      let target = effectiveTarget
      if (mode === 'server') {
        const check = validateServerUrl(serverUrl, allowInsecureLan)
        if (!check.valid) {
          setValidationError(check.error || 'Invalid server URL')
          return
        }
        target = check.normalized
      } else if (platform === 'android') {
        if (getServerConfig().mode !== 'local') {
          setValidationError('Apply Local workspace before testing the embedded backend.')
          return
        }
        target = await ensureAndroidLocalBackend()
      }
      const res = await testServerConnection(target, mode === 'server')
      setTestResult({ ok: res.ok, text: res.statusText })
    } catch (error) {
      setTestResult({ ok: false, text: error instanceof Error ? error.message : 'Backend unavailable' })
    } finally {
      setTesting(false)
    }
  }

  const saveConfig = () => {
    setValidationError('')
    setSavedNotice('')
    const previous = getServerConfig()
    const normalized = mode === 'server' ? validateServerUrl(serverUrl, allowInsecureLan) : null
    if (normalized && !normalized.valid) {
      setValidationError(normalized.error || 'Invalid server URL')
      return
    }
    const normalizedUrl = normalized?.normalized || ''
    const changed = previous.mode !== mode || (mode === 'server' && previous.serverUrl !== normalizedUrl)
    setServerConfig({ mode, serverUrl: normalizedUrl, allowInsecureLan })
    if (platform !== 'web' && changed) {
      // Clear any in-memory UI/account state from the other workspace.
      // Refresh credentials remain in separate secure-storage entries.
      setToken(null)
      setCsrfToken(null)
      window.location.reload()
      return
    }
    setSavedNotice(
      mode === 'server'
        ? 'Connected server endpoint saved. Accounts and investigations belong to that backend instance.'
        : 'Local workspace mode saved.',
    )
    onChanged?.()
  }

  return (
    <div className={compact ? 'server-panel server-panel-compact' : 'server-panel'}>
      <div className="server-mode-pills" role="group" aria-label="Backend operating mode">
        {(platform !== 'android' || hasEmbeddedAndroidBackend()) && <button
          type="button"
          className={mode === 'local' ? 'active' : ''}
          onClick={() => {
            setMode('local')
            setValidationError('')
            setTestResult(null)
          }}
        >
          <Laptop size={14} /> Local workspace
        </button>}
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
                ? 'Starts the backend bundled in this APK. Accounts and saved work stay on this device. Internet is optional for local work and required for supported live lookups, such as manual DNS.'
                : 'Uses the local or same-origin ARGUS backend. Investigations and accounts are stored in that backend’s database.')
          : 'Connects to your own ARGUS deployment or hosted backend. Accounts belong to the backend where they are registered; switching servers changes workspaces without moving local data.'}
      </p>

      {mode === 'server' && (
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
