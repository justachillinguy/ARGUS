import { lazy, Suspense, useEffect, useState } from 'react'
import './username-workbench.css'
import './contextual-dorks.css'
import './map-intelligence.css'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api, getToken, setToken, User } from './lib/api'
import { useAuth } from './store/auth'
import { Layout } from './components/Layout'
import { ArgusBootScreen } from './components/ArgusBrand'
const AuthPage = lazy(() => import('./pages/AuthPage').then((module) => ({ default: module.AuthPage })))
const PasswordChangePage = lazy(() => import('./pages/PasswordChangePage').then((module) => ({ default: module.PasswordChangePage })))
const DashboardPage = lazy(() => import('./pages/DashboardPage').then((module) => ({ default: module.DashboardPage })))
const InvestigationsPage = lazy(() => import('./pages/InvestigationsPage').then((module) => ({ default: module.InvestigationsPage })))
const WorkspacePage = lazy(() => import('./pages/WorkspacePage').then((module) => ({ default: module.WorkspacePage })))
const GraphPage = lazy(() => import('./pages/GraphPage').then((module) => ({ default: module.GraphPage })))
const MapPage = lazy(() => import('./pages/MapPage').then((module) => ({ default: module.MapPage })))
const ModulesPage = lazy(() => import('./pages/ModulesPage').then((module) => ({ default: module.ModulesPage })))
const AnalystPage = lazy(() => import('./pages/AnalystPage').then((module) => ({ default: module.AnalystPage })))
const IntelligencePage = lazy(() => import('./pages/IntelligencePage').then((module) => ({ default: module.IntelligencePage })))
const DorksPage = lazy(() => import('./pages/DorksPage').then((module) => ({ default: module.DorksPage })))
const UsernameWorkbenchPage = lazy(() => import('./pages/UsernameWorkbenchPage').then((module) => ({ default: module.UsernameWorkbenchPage })))
const ProviderScoutPage = lazy(() => import('./pages/ProviderScoutPage').then((module) => ({ default: module.ProviderScoutPage })))
const SearchFabricPage = lazy(() => import('./pages/SearchFabricPage').then((module) => ({ default: module.SearchFabricPage })))
const AuditPage = lazy(() => import('./pages/UtilityPages').then((module) => ({ default: module.AuditPage })))
const EntitiesPage = lazy(() => import('./pages/UtilityPages').then((module) => ({ default: module.EntitiesPage })))
const ReportsPage = lazy(() => import('./pages/UtilityPages').then((module) => ({ default: module.ReportsPage })))
const SearchPage = lazy(() => import('./pages/UtilityPages').then((module) => ({ default: module.SearchPage })))
const SettingsPage = lazy(() => import('./pages/UtilityPages').then((module) => ({ default: module.SettingsPage })))
const UsersPage = lazy(() => import('./pages/UtilityPages').then((module) => ({ default: module.UsersPage })))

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
  if (checking) return <ArgusBootScreen label="INITIALIZING ARGUS" />
  return <Suspense fallback={<ArgusBootScreen label="LOADING WORKSPACE" />}><Routes>
    <Route path="/login" element={<AuthPage/>}/>
    <Route path="/change-password" element={<Protected><PasswordChangePage/></Protected>}/>
    <Route path="/" element={<Protected><Layout><DashboardPage/></Layout></Protected>}/>
    <Route path="/investigations" element={<Protected><Layout><InvestigationsPage/></Layout></Protected>}/>
    <Route path="/investigations/:id" element={<Protected><Layout><WorkspacePage/></Layout></Protected>}/>
    <Route path="/investigations/:id/graph" element={<Protected><Layout><GraphPage/></Layout></Protected>}/>
    <Route path="/investigations/:id/map" element={<Protected><Layout><MapPage/></Layout></Protected>}/>
    <Route path="/graph" element={<Protected><Layout><GraphPage/></Layout></Protected>}/>
    <Route path="/map" element={<Protected><Layout><MapPage/></Layout></Protected>}/>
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
  </Routes></Suspense>
}
