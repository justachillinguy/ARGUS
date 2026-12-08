import { KeyRound, ShieldAlert } from 'lucide-react'
import { useAuth } from '../store/auth'
import { Card } from '../components/ui/Card'
import { PasswordChangeForm } from '../components/PasswordChangeForm'

export function PasswordChangePage() {
  const user = useAuth((state) => state.user)
  return <div className="auth-screen"><div className="auth-grid"/><Card className="mandatory-password-card">
    <div className="settings-icon"><KeyRound size={18}/></div>
    <div className="eyebrow">ACCOUNT SECURITY</div>
    <h1>{user?.must_change_password ? 'Change the initial password' : 'Change password'}</h1>
    {user?.must_change_password && <div className="scope-note"><ShieldAlert size={15}/> The first-run `argus` account must choose a private password before using ARGUS.</div>}
    <p>Use at least 12 characters with letters and numbers. Your password is stored as a scrypt hash.</p>
    <PasswordChangeForm mandatory={Boolean(user?.must_change_password)} />
  </Card></div>
}
