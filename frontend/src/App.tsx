import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import './username-workbench.css'
import './contextual-dorks.css'
import './map-intelligence.css'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, getToken, refreshAuthSession, setToken, User } from './lib/api'
import { initConnectivityAndPwa, probeBackendHealth, useConnectivity, useWorkspaceStatusLabel } from './lib/connectivity'
import {
  ensureDesktopLocalBackend,
  ensureAndroidLocalBackend,
  getAppFullscreenState,
  getPlatformKind,
  hasEmbeddedAndroidBackend,
  getServerConfig,
  isCapacitorNative,
  isTauriRuntime,
  openExternalUrl,
  toggleAppFullscreen,
} from './lib/platform'
import { useAuth } from './store/auth'
import { Layout } from './components/Layout'
import { ArgusBootScreen, ArgusLogoLockup } from './components/ArgusBrand'
import { ServerConnectionPanel } from './components/ServerConnectionPanel'
import { Button } from './components/ui/Button'
import { TermuxReconnectNotice, TermuxSetup } from './components/TermuxSetup'
import { usesTermuxConnection } from './lib/termux'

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
  const manualLogout = useAuth((state) => state.manualLogout)
  const location = useLocation()
  if (!user) {
    if (manualLogout) return <Navigate to="/login" replace />
    const intended = `${location.pathname}${location.search || ''}`
    return <Navigate to="/login" replace state={intended && intended !== '/' ? { from: intended } : undefined} />
  }
  if (user.must_change_password && location.pathname !== '/change-password') return <Navigate to="/change-password" replace />
  return children
}

export default function App() {
  const [needsTermuxSetup, setNeedsTermuxSetup] = useState(() =>
    getPlatformKind() === 'android' && !hasEmbeddedAndroidBackend() && !getServerConfig().serverUrl)
  const [checking, setChecking] = useState(true)
  const queryClient = useQueryClient()
  const workspaceStatus = useWorkspaceStatusLabel()
  const backendStatus = useConnectivity((s) => s.backendStatus)
  const termuxConnection = usesTermuxConnection()
  const [bootError, setBootError] = useState('')
  const setUser = useAuth((state) => state.setUser)
  const navigate = useNavigate()
  const location = useLocation()

  useEffect(() => initConnectivityAndPwa(), [termuxConnection])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'F11') {
        event.preventDefault()
        void toggleAppFullscreen()
      } else if (event.key === 'Escape' && isTauriRuntime()) {
        void getAppFullscreenState().then((isFs) => {
          if (isFs) void toggleAppFullscreen()
        })
      }
    }
    const onExternalAnchorClick = (event: MouseEvent) => {
      if (!isTauriRuntime() && !isCapacitorNative()) return
      const target = event.target as HTMLElement | null
      const anchor = target?.closest?.('a[href]') as HTMLAnchorElement | null
      if (!anchor) return
      const href = anchor.getAttribute('href') || ''
      if (!/^https?:\/\//i.test(href)) return
      try {
        const destOrigin = new URL(href).origin
        if (destOrigin === window.location.origin) return
      } catch {
        return
      }
      if (anchor.target === '_blank' || isTauriRuntime() || isCapacitorNative()) {
        event.preventDefault()
        void openExternalUrl(href)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    document.addEventListener('click', onExternalAnchorClick)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('click', onExternalAnchorClick)
    }
  }, [])

  useEffect(() => {
    if (!isCapacitorNative()) return
    const capApp = (window as any).Capacitor?.Plugins?.App
    if (!capApp?.addListener) return
    const handle = capApp.addListener('backButton', ({ canGoBack }: { canGoBack: boolean }) => {
      if (canGoBack && location.pathname !== '/' && location.pathname !== '/login') {
        navigate(-1)
      } else {
        capApp.minimizeApp?.()
      }
    })
    return () => {
      void Promise.resolve(handle).then((h: any) => h?.remove?.())
    }
  }, [location.pathname, navigate])

  const bootstrapSession = useCallback(async () => {
    setChecking(true)
    setBootError('')
    const status = useConnectivity.getState()
    status.setBackendStatus('starting')
    const cfg = getServerConfig()
    const embedded = cfg.mode === 'local' && (isTauriRuntime() || isCapacitorNative())
    try {
      if (embedded) {
        if (isTauriRuntime()) await ensureDesktopLocalBackend()
        else await ensureAndroidLocalBackend()
      }
      try {
        const { version } = await probeBackendHealth()
        status.setBackendStatus('ready', '', version)
      } catch {
        if (embedded) throw new Error('The local engine did not answer its readiness check.')
        status.setBackendStatus('unavailable', 'Check the ARGUS server endpoint and try again.')
        // A connected-only install can reach the connection controls without
        // sending credentials to an absent/unhealthy or incorrect endpoint.
        return
      }

      const token = getToken()
      if (token) {
        try {
          const me = await api<User>('/api/v1/auth/me')
          setUser(me)
          return
        } catch {
          setToken(null)
        }
      }

      const refreshed = await refreshAuthSession()
      if (refreshed?.user) {
        setUser(refreshed.user)
      } else {
        setUser(null)
      }
    } catch (err) {
      status.setBackendStatus('error', 'The local engine could not initialize.')
      setBootError(err instanceof Error ? err.message : 'Unable to start local ARGUS backend')
      setUser(null)
    } finally {
      setChecking(false)
    }
  }, [setUser])

  useEffect(() => {
    if (!needsTermuxSetup) void bootstrapSession()
  }, [bootstrapSession, needsTermuxSetup])

  useEffect(() => {
    if (checking || needsTermuxSetup) return
    const controller = new AbortController()
    let timer: number | undefined
    let inFlight = false
    let attempt = 0
    const localNative = getServerConfig().mode === 'local' && (isTauriRuntime() || isCapacitorNative())
    const queue = (delay: number) => {
      if (controller.signal.aborted || inFlight || timer !== undefined || document.hidden) return
      timer = window.setTimeout(() => {
        timer = undefined
        void checkAndRecover()
      }, delay)
    }
    const checkAndRecover = async () => {
      if (controller.signal.aborted || inFlight) return
      const status = useConnectivity.getState()
      if (status.backendStatus === 'recovering') return // Manual restart owns readiness until reload.
      if (!localNative && !termuxConnection && status.networkStatus === 'offline') return
      inFlight = true
      try {
        let version: string | undefined
        try {
          ({ version } = await probeBackendHealth(controller.signal))
        } catch (error) {
          if (!localNative || controller.signal.aborted) throw error
          status.setBackendStatus('recovering')
          if (isTauriRuntime()) await ensureDesktopLocalBackend()
          else await ensureAndroidLocalBackend()
          if (controller.signal.aborted) return
          ;({ version } = await probeBackendHealth(controller.signal))
        }
        if (controller.signal.aborted) return
        const regained = useConnectivity.getState().backendStatus !== 'ready'
        status.setBackendStatus('ready', '', version)
        attempt = 0
        if (bootError) {
          void bootstrapSession()
        } else if (regained) {
          if (!useAuth.getState().user && !useAuth.getState().manualLogout) {
            const session = await refreshAuthSession()
            if (!controller.signal.aborted && session?.user && !useAuth.getState().manualLogout) setUser(session.user)
          }
          if (!controller.signal.aborted) void queryClient.invalidateQueries()
        }
      } catch {
        if (!controller.signal.aborted) {
          status.setBackendStatus('unavailable', localNative
            ? 'The local engine did not respond. Retry or restart it from Settings.'
            : 'The configured server did not respond.')
          attempt += 1
        }
      } finally {
        inFlight = false
        if (termuxConnection && attempt === 0) queue(12000)
        else if (termuxConnection && attempt <= 4) queue(Math.min(30000, 3000 * 2 ** attempt))
        else if (attempt > 0 && attempt <= 4) queue(Math.min(30_000, 1000 * 2 ** attempt))
      }
    }
    const onResume = () => {
      attempt = 0
      if (timer !== undefined && termuxConnection) {
        window.clearTimeout(timer)
        timer = undefined
      }
      queue(300)
    }
    const onVisibilityChange = () => {
      if (!document.hidden) onResume()
      else if (timer !== undefined) {
        window.clearTimeout(timer)
        timer = undefined
      }
    }
    const unsubscribe = useConnectivity.subscribe((next, prev) => {
      if ((next.networkStatus === 'online' && prev.networkStatus !== 'online')
          || (next.backendStatus === 'unavailable' && prev.backendStatus === 'ready')) onResume()
    })
    window.addEventListener('focus', onResume)
    window.addEventListener('argus-native-resume', onResume)
    if (termuxConnection) {
      document.addEventListener('visibilitychange', onVisibilityChange)
      window.addEventListener('argus-termux-retry', onResume)
      queue(useConnectivity.getState().backendStatus === 'ready' ? 12000 : 1000)
    } else if (useConnectivity.getState().backendStatus === 'unavailable' && localNative) queue(1000)
    return () => {
      controller.abort()
      if (timer !== undefined) window.clearTimeout(timer)
      unsubscribe()
      window.removeEventListener('focus', onResume)
      window.removeEventListener('argus-native-resume', onResume)
      document.removeEventListener('visibilitychange', onVisibilityChange)
      window.removeEventListener('argus-termux-retry', onResume)
    }
  }, [checking, bootError, bootstrapSession, queryClient, setUser, needsTermuxSetup, termuxConnection])

  if (needsTermuxSetup) return <TermuxSetup onConnected={() => setNeedsTermuxSetup(false)} />
  if (checking) return <ArgusBootScreen label={workspaceStatus.toUpperCase()} />
  if (bootError) {
    return (
      <div className="boot-screen">
        <div className="boot-error-card">
          <ArgusLogoLockup size="lg" subtitle="LOCAL WORKSPACE STARTUP" />
          <h1>Local backend did not initialize</h1>
          <p>{bootError}</p>
          <div className="row-actions">
            <Button onClick={() => void bootstrapSession()}>Retry local startup</Button>
          </div>
          <div style={{ width: '100%', marginTop: 12 }}>
            <ServerConnectionPanel compact onChanged={() => void bootstrapSession()} />
          </div>
        </div>
      </div>
    )
  }

  return (
    <Suspense fallback={<ArgusBootScreen label="LOADING WORKSPACE" />}>
      {termuxConnection && (backendStatus === 'unavailable' || backendStatus === 'error') && <TermuxReconnectNotice />}
      <Routes>
        <Route path="/login" element={<AuthPage />} />
        <Route path="/change-password" element={<Protected><PasswordChangePage /></Protected>} />
        <Route path="/" element={<Protected><Layout><DashboardPage /></Layout></Protected>} />
        <Route path="/investigations" element={<Protected><Layout><InvestigationsPage /></Layout></Protected>} />
        <Route path="/investigations/:id" element={<Protected><Layout><WorkspacePage /></Layout></Protected>} />
        <Route path="/investigations/:id/graph" element={<Protected><Layout><GraphPage /></Layout></Protected>} />
        <Route path="/investigations/:id/map" element={<Protected><Layout><MapPage /></Layout></Protected>} />
        <Route path="/graph" element={<Protected><Layout><GraphPage /></Layout></Protected>} />
        <Route path="/map" element={<Protected><Layout><MapPage /></Layout></Protected>} />
        <Route path="/entities" element={<Protected><Layout><EntitiesPage /></Layout></Protected>} />
        <Route path="/search" element={<Protected><Layout><SearchPage /></Layout></Protected>} />
        <Route path="/search-fabric" element={<Protected><Layout><SearchFabricPage /></Layout></Protected>} />
        <Route path="/dorks" element={<Protected><Layout><DorksPage /></Layout></Protected>} />
        <Route path="/usernames" element={<Protected><Layout><UsernameWorkbenchPage /></Layout></Protected>} />
        <Route path="/intelligence" element={<Protected><Layout><IntelligencePage /></Layout></Protected>} />
        <Route path="/ai" element={<Protected><Layout><AnalystPage /></Layout></Protected>} />
        <Route path="/reports" element={<Protected><Layout><ReportsPage /></Layout></Protected>} />
        <Route path="/modules" element={<Protected><Layout><ModulesPage /></Layout></Protected>} />
        <Route path="/sources" element={<Protected><Layout><ModulesPage /></Layout></Protected>} />
        <Route path="/provider-scout" element={<Protected><Layout><ProviderScoutPage /></Layout></Protected>} />
        <Route path="/settings" element={<Protected><Layout><SettingsPage /></Layout></Protected>} />
        <Route path="/users" element={<Protected><Layout><UsersPage /></Layout></Protected>} />
        <Route path="/audit" element={<Protected><Layout><AuditPage /></Layout></Protected>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
