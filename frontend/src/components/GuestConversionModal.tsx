import { FormEvent, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Download, Eye, EyeOff, ShieldCheck, UserPlus, X } from 'lucide-react'
import {
  convertGuestAccount,
  downloadInvestigationBundle,
  fetchAuthStatus,
  fetchGuestSummary,
  GuestSummary,
} from '../lib/api'
import { useAuth } from '../store/auth'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { Badge } from './ui/Badge'

type Props = {
  onClose: () => void
  initialTab?: 'register' | 'login'
}

export function GuestConversionModal({ onClose, initialTab = 'register' }: Props) {
  const queryClient = useQueryClient()
  const setUser = useAuth((s) => s.setUser)
  const [tab, setTab] = useState<'register' | 'login'>(initialTab)
  const [email, setEmail] = useState('')
  const [displayName, setDisplayName] = useState('Investigator')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [previewData, setPreviewData] = useState<{
    summary: GuestSummary
    destinationEmail: string
    destinationName: string
  } | null>(null)

  const { data: status } = useQuery({ queryKey: ['auth-status'], queryFn: fetchAuthStatus })
  const { data: summary } = useQuery({ queryKey: ['guest-summary'], queryFn: fetchGuestSummary })

  const registrationAllowed = status?.registration_open ?? true

  const summaryLine = summary
    ? `${summary.investigations_count} investigation(s) · ${summary.evidence_count} evidence record(s) · ${summary.entities_count} entities · ${summary.attachments_count} attachment(s)`
    : 'Loading guest workspace summary...'

  const handleExportFirst = async () => {
    setError('')
    setExporting(true)
    try {
      await downloadInvestigationBundle()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Export failed')
    } finally {
      setExporting(false)
    }
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')

    if (tab === 'register') {
      if (password !== confirmPassword) {
        setError('Passwords do not match')
        return
      }
      if (password.length < 12 || !/[a-zA-Z]/.test(password) || !/\d/.test(password)) {
        setError('Password must be at least 12 characters and include letters and numbers')
        return
      }
      setLoading(true)
      try {
        const res = await convertGuestAccount({
          mode: 'register',
          email,
          password,
          display_name: displayName,
          confirm_transfer: true,
        })
        setUser(res.user)
        await queryClient.invalidateQueries()
        onClose()
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Account creation and transfer failed')
      } finally {
        setLoading(false)
      }
      return
    }

    // Sign in to existing account: preview first when guest has data and user hasn't confirmed yet
    setLoading(true)
    try {
      if (!previewData && summary?.has_data) {
        const prev = await convertGuestAccount({
          mode: 'login',
          email,
          password,
          confirm_transfer: false,
        })
        if (prev.preview && prev.summary && prev.destination_user) {
          setPreviewData({
            summary: prev.summary,
            destinationEmail: prev.destination_user.email,
            destinationName: prev.destination_user.display_name,
          })
          setLoading(false)
          return
        }
      }
      const res = await convertGuestAccount({
        mode: 'login',
        email,
        password,
        confirm_transfer: true,
      })
      setUser(res.user)
      await queryClient.invalidateQueries()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign in and transfer failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="guest-convert-title">
      <div className="modal-card guest-convert-modal">
        <div className="modal-head">
          <div>
            <div className="eyebrow">SAVE GUEST WORKSPACE</div>
            <h2 id="guest-convert-title">Convert guest session to an account</h2>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div className="scope-note">
          <span>WORKSPACE SUMMARY</span>
          <p>{summaryLine}</p>
          {summary?.guest_expires_at && (
            <small className="muted">
              Guest data expires on {new Date(summary.guest_expires_at).toLocaleDateString()} unless saved to an account or exported.
            </small>
          )}
        </div>

        <div className="workspace-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'register'}
            className={tab === 'register' ? 'active' : ''}
            onClick={() => { setTab('register'); setError(''); setPreviewData(null) }}
          >
            <UserPlus size={14} /> Create account
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'login'}
            className={tab === 'login' ? 'active' : ''}
            onClick={() => { setTab('login'); setError(''); setPreviewData(null) }}
          >
            <ShieldCheck size={14} /> Sign in to existing
          </button>
        </div>

        {tab === 'register' && !registrationAllowed && (
          <div className="scope-note">
            <span>REGISTRATION CLOSED ON THIS SERVER</span>
            <p>
              This ARGUS server only allows administrator-provisioned accounts. Sign in to an existing account to transfer
              your guest investigations, or export your workspace bundle below.
            </p>
          </div>
        )}

        {previewData && (
          <div className="guest-preview-box">
            <div className="row-actions">
              <b>Confirm workspace transfer</b>
              <Badge className="status-warning">Ready to merge</Badge>
            </div>
            <p>
              Destination account: <b>{previewData.destinationName}</b> (<code>{previewData.destinationEmail}</code>).
              Existing investigations on that account will be preserved, and{' '}
              <b>
                {previewData.summary.investigations_count} investigation(s) · {previewData.summary.evidence_count} evidence record(s) ·{' '}
                {previewData.summary.entities_count} entities · {previewData.summary.attachments_count} attachment(s)
              </b>{' '}
              will be transferred atomically.
            </p>
          </div>
        )}

        <form className="auth-form" onSubmit={handleSubmit}>
          {tab === 'register' && (
            <label>
              Display name
              <Input
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                required
                minLength={2}
                placeholder="Lead Analyst"
              />
            </label>
          )}
          <label>
            {tab === 'register' ? 'Email address' : 'Username or email'}
            <Input
              type={tab === 'register' ? 'email' : 'text'}
              value={email}
              onChange={(e) => { setEmail(e.target.value); setPreviewData(null) }}
              required
              placeholder={tab === 'register' ? 'analyst@organization.com' : 'argus or analyst@organization.com'}
            />
          </label>
          <label>
            Password
            <div className="password-field">
              <Input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => { setPassword(e.target.value); setPreviewData(null) }}
                required
                minLength={tab === 'register' ? 12 : 1}
                placeholder={tab === 'register' ? 'At least 12 characters (letters + numbers)' : 'Account password'}
              />
              <button
                type="button"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                onClick={() => setShowPassword((v) => !v)}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </label>
          {tab === 'register' && (
            <label>
              Confirm password
              <Input
                type={showPassword ? 'text' : 'password'}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                minLength={12}
                placeholder="Re-enter password"
              />
            </label>
          )}

          {error && <div className="error-message" role="alert">{error}</div>}

          <div className="modal-actions">
            <Button
              type="button"
              variant="secondary"
              onClick={handleExportFirst}
              disabled={exporting || !summary?.has_data}
            >
              <Download size={14} /> {exporting ? 'Exporting...' : 'Export bundle'}
            </Button>
            <Button
              type="submit"
              disabled={loading || (tab === 'register' && !registrationAllowed)}
            >
              {loading
                ? 'Transferring...'
                : tab === 'register'
                  ? 'Create account & transfer'
                  : previewData
                    ? 'Confirm transfer & sign in'
                    : summary?.has_data
                      ? 'Verify account & preview transfer'
                      : 'Sign in'}
              <ArrowRight size={14} />
            </Button>
          </div>
        </form>
      </div>
    </div>
  )
}
