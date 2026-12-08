import { FormEvent, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, Eye, EyeOff, ShieldCheck } from 'lucide-react'
import { api, setToken, User } from '../lib/api'
import { useAuth } from '../store/auth'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { ArgusEyeMark, ArgusLogoLockup } from '../components/ArgusBrand'

export function AuthPage() {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [initialized, setInitialized] = useState<boolean | null>(null)
  const [defaultLoginAvailable, setDefaultLoginAvailable] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('Lead Analyst')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const setUser = useAuth((state) => state.setUser)
  const navigate = useNavigate()

  useEffect(() => { api<{initialized: boolean; default_login_available?: boolean}>('/api/v1/auth/status').then((r) => { setInitialized(r.initialized); setDefaultLoginAvailable(Boolean(r.default_login_available)); if (!r.initialized) setMode('register') }).catch(() => setInitialized(false)) }, [])

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError(''); setLoading(true)
    try {
      const path = mode === 'login' ? '/api/v1/auth/login' : '/api/v1/auth/register'
      const body = mode === 'login' ? { email, password } : { email, password, display_name: name }
      const result = await api<{access_token: string; user: User}>(path, { method: 'POST', body: JSON.stringify(body) })
      setToken(result.access_token); setUser(result.user); navigate(result.user.must_change_password ? '/change-password' : '/')
    } catch (e) { setError(e instanceof Error ? e.message : 'Authentication failed') }
    finally { setLoading(false) }
  }

  return <div className="auth-screen"><div className="auth-grid"/><div className="auth-card"><div className="auth-brand"><ArgusLogoLockup size="lg" subtitle="EVIDENCE-FIRST INTELLIGENCE" /></div><div className="auth-intro"><div className="eyebrow"><span className="status-dot"/> SECURE LOCAL WORKSPACE</div><h1>{mode === 'register' ? 'Initialize your workspace.' : 'Welcome back, analyst.'}</h1><p>{mode === 'register' ? 'Create the first administrator account to initialize ARGUS on this device.' : 'Sign in to continue your investigations and intelligence work.'}</p>{defaultLoginAvailable && mode === 'login' && <div className="scope-note">First-run local account: username <b>argus</b>, password <b>argus</b>. Changing this password is mandatory before other workspace actions are allowed.</div>}</div>
      <form className="auth-form" onSubmit={submit}>{mode === 'register' && <label>Display name<Input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} placeholder="Lead Analyst"/></label>}<label>{mode === 'login' ? 'Username or email' : 'Email address'}<Input type={mode === 'register' ? 'email' : 'text'} value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" placeholder={mode === 'register' ? 'analyst@organization.com' : 'argus or analyst@organization.com'}/></label><label>Password<div className="password-field"><Input type={showPassword ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} required minLength={mode === 'register' ? 12 : 1} autoComplete={mode === 'register' ? 'new-password' : 'current-password'} placeholder={mode === 'register' ? 'At least 12 characters' : 'Your password'}/><button type="button" aria-label={showPassword ? 'Hide password' : 'Show password'} onClick={() => setShowPassword(!showPassword)}>{showPassword ? <EyeOff size={16}/> : <Eye size={16}/>}</button></div></label>{error && <div className="error-message">{error}</div>}<Button type="submit" disabled={loading || initialized === null} className="auth-submit">{loading ? 'Please wait...' : mode === 'register' ? 'Initialize ARGUS' : 'Sign in'}<ArrowRight size={16}/></Button></form>
      <div className="auth-security"><ShieldCheck size={16}/><span>Local authentication · Passwords are stored as scrypt hashes</span></div></div><div className="auth-side"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="glow-node"><ArgusEyeMark size={50} animated /></div><div className="auth-side-copy"><span>SEE THE CONNECTIONS. FOLLOW THE EVIDENCE.</span><h2>Every signal.<br/>One investigation.</h2><p>A unified workspace for passive collection, traceable evidence, and relationship analysis.</p></div><div className="auth-side-foot"><span>ARGUS INTELLIGENCE</span><span>LOCAL NODE · PASSIVE OSINT</span></div></div></div>
}
