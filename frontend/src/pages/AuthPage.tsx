import { FormEvent, useCallback, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  ArrowRight, Eye, EyeOff, HelpCircle, Server, ShieldCheck, UserCheck, UserPlus,
} from 'lucide-react'
import {
  AuthStatusResponse,
  fetchAuthStatus,
  loginAccount,
  registerAccount,
  startGuestSession,
} from '../lib/api'
import { getServerConfig, usesEmbeddedAndroidBackend } from '../lib/platform'
import { useConnectivity, useWorkspaceStatusLabel } from '../lib/connectivity'
import { useAuth } from '../store/auth'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { ArgusEyeMark, ArgusLogoLockup } from '../components/ArgusBrand'
import { ServerConnectionPanel } from '../components/ServerConnectionPanel'

export function AuthPage() {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [status, setStatus] = useState<AuthStatusResponse | null>(null)
  const [statusError, setStatusError] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [name, setName] = useState('Lead Analyst')
  const [showPassword, setShowPassword] = useState(false)
  const [showServerConfig, setShowServerConfig] = useState(false)
  const [showRecoveryHelp, setShowRecoveryHelp] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [guestLoading, setGuestLoading] = useState(false)
  const setUser = useAuth((state) => state.setUser)
  const navigate = useNavigate()
  const location = useLocation()
  const rawFrom = (location.state as { from?: string } | null)?.from
  const redirectTarget = typeof rawFrom === 'string' && rawFrom.startsWith('/') && !rawFrom.startsWith('//') && rawFrom !== '/login'
    ? rawFrom
    : '/'

  const activeBackendStatus = useConnectivity((s) => s.backendStatus)
  const modeLabel = useWorkspaceStatusLabel().toUpperCase()
  const serverConfig = getServerConfig()

  const loadStatus = useCallback(() => {
    setStatusError('')
    fetchAuthStatus()
      .then((res) => {
        setStatus(res)
        if (!res.initialized) setMode('register')
      })
      .catch((err) => {
        setStatus(null)
        if (!usesEmbeddedAndroidBackend()) setShowServerConfig(true)
        setStatusError(err instanceof Error ? err.message : 'Unable to reach ARGUS backend')
      })
  }, [])

  useEffect(() => {
    loadStatus()
  }, [loadStatus, activeBackendStatus === 'ready'])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    if (mode === 'register') {
      if (password !== confirmPassword) {
        setError('Passwords do not match')
        return
      }
      if (password.length < 12 || !/[a-zA-Z]/.test(password) || !/\d/.test(password)) {
        setError('Password must be at least 12 characters and include letters and numbers')
        return
      }
    }
    setLoading(true)
    try {
      const result = mode === 'login'
        ? await loginAccount(email, password)
        : await registerAccount(email, password, name)
      setUser(result.user)
      navigate(result.user.must_change_password ? '/change-password' : redirectTarget, { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  const enterAsGuest = async () => {
    setError('')
    setGuestLoading(true)
    try {
      const result = await startGuestSession()
      setUser(result.user)
      navigate(redirectTarget, { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not start guest session')
    } finally {
      setGuestLoading(false)
    }
  }

  const registrationAllowed = status?.registration_open ?? true
  const guestAllowed = status?.guest_enabled ?? true
  const initialSetup = Boolean(status && !status.initialized)


  return (
    <div className="auth-screen">
      <div className="auth-grid" />
      <div className="auth-card">
        <div className="auth-brand">
          <ArgusLogoLockup size="lg" subtitle="EVIDENCE-FIRST INTELLIGENCE" />
          <button
            type="button"
            className="auth-server-toggle"
            onClick={() => setShowServerConfig((v) => !v)}
            aria-expanded={showServerConfig}
          >
            <Server size={13} /> {serverConfig.mode === 'server' ? 'Server mode' : 'Local mode'}
          </button>
        </div>

        {showServerConfig && (
          <div className="auth-server-drawer">
            <ServerConnectionPanel compact onChanged={loadStatus} />
          </div>
        )}

        <div className="auth-intro">
          <div className="eyebrow"><span className="status-dot" /> {modeLabel}</div>
          <h1>
            {mode === 'register'
              ? (initialSetup ? 'Initialize your workspace.' : 'Create an ARGUS account.')
              : 'Welcome back, analyst.'}
          </h1>
          <p>
            {mode === 'register'
              ? (initialSetup
                  ? 'Create the first administrator account on this backend, or start immediately as a guest.'
                  : 'Register an analyst account on this ARGUS backend to keep persistent investigations.')
              : 'Sign in to continue your investigations, create an account, or enter immediately as a guest.'}
          </p>
          {status?.default_login_available && mode === 'login' && (
            <div className="scope-note">
              First-run local account: username <b>argus</b>, password <b>argus</b>. Changing this password is mandatory
              before other workspace actions are allowed.
            </div>
          )}
          {statusError && (
            <div className="error-message" role="alert">
              <div>Backend unavailable: {statusError}. {usesEmbeddedAndroidBackend() ? 'Retry the local connection. No server address is needed.' : 'Check your server connection settings above.'}</div>
              <div className="row-actions" style={{ marginTop: 8 }}>
                <Button type="button" size="sm" variant="secondary" onClick={loadStatus}>
                  Retry connection
                </Button>
              </div>
            </div>
          )}
        </div>

        <div className="auth-mode-tabs" role="tablist" aria-label="Authentication mode">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'login'}
            className={mode === 'login' ? 'active' : ''}
            onClick={() => { setMode('login'); setError('') }}
          >
            Sign In
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'register'}
            className={mode === 'register' ? 'active' : ''}
            onClick={() => { setMode('register'); setError('') }}
          >
            <UserPlus size={13} /> Create Account
          </button>
        </div>

        {mode === 'register' && status && !registrationAllowed && (
          <div className="scope-note">
            <span>PUBLIC REGISTRATION DISABLED</span>
            <p>
              This server has closed self-registration. Sign in with an administrator-provisioned account or continue as a guest if permitted.
            </p>
          </div>
        )}

        <form className="auth-form" onSubmit={submit}>
          {mode === 'register' && (
            <label>
              Display name
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                minLength={2}
                placeholder="Lead Analyst"
              />
            </label>
          )}
          <label>
            {mode === 'login' ? 'Username or email' : 'Email address'}
            <Input
              type={mode === 'register' ? 'email' : 'text'}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoComplete="username"
              placeholder={mode === 'register' ? 'analyst@organization.com' : 'argus or analyst@organization.com'}
            />
          </label>
          <label>
            Password
            <div className="password-field">
              <Input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={mode === 'register' ? 12 : 1}
                autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
                placeholder={mode === 'register' ? 'At least 12 characters (letters + numbers)' : 'Your password'}
              />
              <button
                type="button"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                onClick={() => setShowPassword(!showPassword)}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </label>
          {mode === 'register' && (
            <label>
              Confirm password
              <Input
                type={showPassword ? 'text' : 'password'}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                minLength={12}
                autoComplete="new-password"
                placeholder="Re-enter your password"
              />
            </label>
          )}

          {error && <div className="error-message" role="alert">{error}</div>}

          <Button
            type="submit"
            disabled={loading || guestLoading || !status || (mode === 'register' && !registrationAllowed)}
            className="auth-submit"
          >
            {loading
              ? 'Please wait...'
              : mode === 'register'
                ? (initialSetup ? 'Initialize ARGUS' : 'Create Account')
                : 'Sign In'}
            <ArrowRight size={16} />
          </Button>
        </form>

        <div className="auth-guest-divider"><span>OR START IMMEDIATELY</span></div>

        <Button
          type="button"
          variant="secondary"
          className="auth-guest-btn"
          onClick={enterAsGuest}
          disabled={loading || guestLoading || !status || !guestAllowed}
        >
          <UserCheck size={16} />
          {guestLoading ? 'Creating guest workspace...' : 'Continue as Guest'}
        </Button>
        <p className="auth-guest-caption">
          Guest sessions create an isolated, server-authenticated workspace retained for{' '}
          {status?.guest_retention_days ?? 7} days. You can create an account or sign in later and transfer your work.
        </p>

        {mode === 'login' && (
          <div className="auth-recovery-block">
            <button
              type="button"
              className="mini-link"
              onClick={() => setShowRecoveryHelp((v) => !v)}
            >
              <HelpCircle size={12} /> Forgot password or email verification?
            </button>
            {showRecoveryHelp && (
              <div className="scope-note">
                <span>PASSWORD RECOVERY NOT CONFIGURED</span>
                <p>
                  Email delivery is not configured on this ARGUS instance, so reset emails are unavailable.
                  On local or self-hosted nodes, reset an account password with{' '}
                  <code>python argus_cli.py reset-password &lt;email&gt;</code> or ask your instance administrator.
                </p>
              </div>
            )}
          </div>
        )}

        <div className="auth-security">
          <ShieldCheck size={16} />
          <span>Accounts belong to this backend instance · scrypt hashes &amp; revocable sessions</span>
        </div>
      </div>

      <div className="auth-side">
        <div className="orbit orbit-one" />
        <div className="orbit orbit-two" />
        <div className="glow-node"><ArgusEyeMark size={50} animated /></div>
        <div className="auth-side-copy">
          <span>SEE THE CONNECTIONS. FOLLOW THE EVIDENCE.</span>
          <h2>Every signal.<br />One investigation.</h2>
          <p>A unified workspace for passive collection, traceable evidence, and relationship analysis.</p>
        </div>
        <div className="auth-side-foot">
          <span>ARGUS INTELLIGENCE</span>
          <span>WEB · ANDROID · WINDOWS</span>
        </div>
      </div>
    </div>
  )
}
