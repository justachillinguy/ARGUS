import { useEffect, useState } from 'react'
import './username-workbench.css'
import './contextual-dorks.css'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api, getToken, setToken, User } from './lib/api'
import { useAuth } from './store/auth'
import { Layout } from './components/Layout'
import { AuthPage } from './pages/AuthPage'
import { PasswordChangePage } from './pages/PasswordChangePage'
import { DashboardPage } from './pages/DashboardPage'
import { InvestigationsPage } from './pages/InvestigationsPage'
import { WorkspacePage } from './pages/WorkspacePage'
import { GraphPage } from './pages/GraphPage'
import { ModulesPage } from './pages/ModulesPage'
import { AnalystPage } from './pages/AnalystPage'
import { IntelligencePage } from './pages/IntelligencePage'
import { DorksPage } from './pages/DorksPage'
import { UsernameWorkbenchPage } from './pages/UsernameWorkbenchPage'
import { ProviderScoutPage } from './pages/ProviderScoutPage'
import { SearchFabricPage } from './pages/SearchFabricPage'
import { AuditPage, EntitiesPage, ReportsPage, SearchPage, SettingsPage, UsersPage } from './pages/UtilityPages'

function Protected({ children }: { children: JSX.Element }) {
  const user = useAuth((state) => state.user)
  const location = useLocation()
  if (!user) return <Navigate to="/login" replace />
  if (user.must_change_password && location.pathname !== '/change-password') return <Navigate to="/change-password" replace />
  return children
}

export default function App() {
  const [checking, setChecking] = useState(true)
  const setUser = useAuth((state) => state.setUser)
  useEffect(() => {
    const token = getToken()
    if (!token) { setChecking(false); return }
    api<User>('/api/v1/auth/me').then(setUser).catch(() => { setToken(null); setUser(null) }).finally(() => setChecking(false))
  }, [setUser])
  if (checking) return <div className="boot-screen"><div className="boot-mark">A</div><span>INITIALIZING ARGUS</span><div className="boot-line"/></div>
  return <Routes>
    <Route path="/login" element={<AuthPage/>}/>
    <Route path="/change-password" element={<Protected><PasswordChangePage/></Protected>}/>
    <Route path="/" element={<Protected><Layout><DashboardPage/></Layout></Protected>}/>
    <Route path="/investigations" element={<Protected><Layout><InvestigationsPage/></Layout></Protected>}/>
    <Route path="/investigations/:id" element={<Protected><Layout><WorkspacePage/></Layout></Protected>}/>
    <Route path="/investigations/:id/graph" element={<Protected><Layout><GraphPage/></Layout></Protected>}/>
    <Route path="/graph" element={<Protected><Layout><GraphPage/></Layout></Protected>}/>
    <Route path="/entities" element={<Protected><Layout><EntitiesPage/></Layout></Protected>}/>
    <Route path="/search" element={<Protected><Layout><SearchPage/></Layout></Protected>}/>
    <Route path="/search-fabric" element={<Protected><Layout><SearchFabricPage/></Layout></Protected>}/>
    <Route path="/dorks" element={<Protected><Layout><DorksPage/></Layout></Protected>}/>
    <Route path="/usernames" element={<Protected><Layout><UsernameWorkbenchPage/></Layout></Protected>}/>
    <Route path="/intelligence" element={<Protected><Layout><IntelligencePage/></Layout></Protected>}/>
    <Route path="/ai" element={<Protected><Layout><AnalystPage/></Layout></Protected>}/>
    <Route path="/reports" element={<Protected><Layout><ReportsPage/></Layout></Protected>}/>
    <Route path="/modules" element={<Protected><Layout><ModulesPage/></Layout></Protected>}/>
    <Route path="/sources" element={<Protected><Layout><ModulesPage/></Layout></Protected>}/>
    <Route path="/provider-scout" element={<Protected><Layout><ProviderScoutPage/></Layout></Protected>}/>
    <Route path="/settings" element={<Protected><Layout><SettingsPage/></Layout></Protected>}/>
    <Route path="/users" element={<Protected><Layout><UsersPage/></Layout></Protected>}/>
    <Route path="/audit" element={<Protected><Layout><AuditPage/></Layout></Protected>}/>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Routes>
}
