import { FormEvent, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { KeyRound } from 'lucide-react'
import { api, setToken, User } from '../lib/api'
import { useAuth } from '../store/auth'
import { Button } from './ui/Button'
import { Input } from './ui/Input'

export function PasswordChangeForm({ mandatory = false }: { mandatory?: boolean }) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const [pending, setPending] = useState(false)
  const setUser = useAuth((state) => state.setUser)
  const navigate = useNavigate()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    if (newPassword !== confirmPassword) { setError('New password confirmation does not match.'); return }
    if (newPassword.length < 12 || !/[A-Za-z]/.test(newPassword) || !/[0-9]/.test(newPassword)) {
      setError('Use at least 12 characters and include letters and numbers.')
      return
    }
    setPending(true)
    try {
      const result = await api<{ ok: boolean; access_token: string; user: User }>('/api/v1/auth/change-password', {
        method: 'POST', body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      })
      setToken(result.access_token)
      setUser(result.user)
      setDone(true)
      setCurrentPassword(''); setNewPassword(''); setConfirmPassword('')
      if (mandatory) navigate('/', { replace: true })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Password update failed')
    } finally { setPending(false) }
  }

  return <form className="password-change-form" onSubmit={submit}>
    <label>Current password<Input type="password" autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label>
    <label>New password<Input type="password" autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} minLength={12} required /></label>
    <label>Confirm new password<Input type="password" autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} minLength={12} required /></label>
    {error && <div className="error-message">{error}</div>}
    {done && <div className="success-message">Password updated. Use your new password next time you sign in.</div>}
    <Button type="submit" disabled={pending}><KeyRound size={14}/>{pending ? 'Updating…' : mandatory ? 'Change password and continue' : 'Update password'}</Button>
  </form>
}
