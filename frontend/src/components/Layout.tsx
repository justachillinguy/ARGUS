import { ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, Bell, Binary, Boxes, BrainCircuit, BriefcaseBusiness, ChevronDown,
  Download, FileText, Fingerprint, GitFork, Globe2, LayoutDashboard, LogOut, MapPin, Maximize2,
  Menu, Minimize2, Minus, MoreHorizontal, PanelLeftClose, PanelLeftOpen, Plus, Radar, RefreshCw,
  Search, Settings, Shield, Square, Terminal, UserPlus, Users, WifiOff, X,
} from 'lucide-react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../store/auth'
import { useNarrowLayout } from '../lib/useNarrowLayout'
import { api, downloadInvestigationBundle, Investigation, logoutSession } from '../lib/api'
import { applyPwaUpdate, useConnectivity, useWorkspaceStatusLabel } from '../lib/connectivity'
import {
  getAppFullscreenState,
  getPlatformKind,
  getServerConfig,
  usesEmbeddedAndroidBackend,
  minimizeDesktopWindow,
  toggleAppFullscreen,
  toggleDesktopMaximize,
} from '../lib/platform'
import { ArgusEyeMark, ArgusLogoLockup } from './ArgusBrand'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { GuestConversionModal } from './GuestConversionModal'

const nav = [
  { label: 'Overview', path: '/', icon: LayoutDashboard },
  { label: 'Investigations', path: '/investigations', icon: BriefcaseBusiness },
  { label: 'Intelligence engine', path: '/intelligence', icon: Binary },
  { label: 'Intelligence graph', path: '/graph', icon: GitFork },
  { label: 'Map intelligence', path: '/map', icon: MapPin },
  { label: 'Entity explorer', path: '/entities', icon: Globe2 },
  { label: 'Search center', path: '/search', icon: Search },
  { label: 'Search Fabric', path: '/search-fabric', icon: Globe2 },
  { label: 'Username workbench', path: '/usernames', icon: Fingerprint },
  { label: 'GHDB Dorks & OSINT', path: '/dorks', icon: Terminal },
  { label: 'AI analyst', path: '/ai', icon: BrainCircuit },
  { label: 'Reports', path: '/reports', icon: FileText },
]
const systemNav = [
  { label: 'Data sources', path: '/sources', icon: Activity },
  { label: 'Provider Scout', path: '/provider-scout', icon: Radar },
  { label: 'Module marketplace', path: '/modules', icon: Boxes },
  { label: 'User management', path: '/users', icon: Users },
  { label: 'Audit logs', path: '/audit', icon: Shield },
  { label: 'Settings', path: '/settings', icon: Settings },
]

export function Layout({ children }: { children: ReactNode }) {
  const user = useAuth((state) => state.user)
  const clear = useAuth((state) => state.clear)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const workspaceStatus = useWorkspaceStatusLabel()
  const networkStatus = useConnectivity((s) => s.networkStatus)
  const backendStatus = useConnectivity((s) => s.backendStatus)
  const backendDetail = useConnectivity((s) => s.backendDetail)
  const hasNetworkWarning = networkStatus === 'offline' || networkStatus === 'limited'
  const hasBackendWarning = backendStatus === 'unavailable' || backendStatus === 'error' || backendStatus === 'recovering'
  const updateAvailable = useConnectivity((s) => s.updateAvailable)
  const installPromptEvent = useConnectivity((s) => s.installPromptEvent)
  const setInstallPromptEvent = useConnectivity((s) => s.setInstallPromptEvent)

  const activeRouteLabel = useMemo(() => {
    const found = [...nav, ...systemNav].find((item) => item.path === '/' ? pathname === '/' : pathname.startsWith(item.path))
    return found?.label || 'Workspace detail'
  }, [pathname])

  const [mobileOpen, setMobileOpen] = useState(false)
  const narrow = useNarrowLayout()
  const drawerOpen = narrow && mobileOpen
  const drawerRef = useRef<HTMLElement>(null)
  const closeDrawerRef = useRef<HTMLButtonElement>(null)
  const drawerTrigger = useRef<HTMLButtonElement | null>(null)
  const [showConvertModal, setShowConvertModal] = useState(false)
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem('argus_sidebar_collapsed') === '1' } catch { return false }
  })
  const [workspaceOpen, setWorkspaceOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [isFullscreen, setIsFullscreen] = useState(false)

  useEffect(() => {
    void getAppFullscreenState().then(setIsFullscreen)
    const onFsChange = () => {
      void getAppFullscreenState().then(setIsFullscreen)
    }
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === 'F11' || e.key === 'Escape') {
        window.setTimeout(() => { void getAppFullscreenState().then(setIsFullscreen) }, 60)
      }
    }
    document.addEventListener('fullscreenchange', onFsChange)
    window.addEventListener('keyup', onKeyUp)
    return () => {
      document.removeEventListener('fullscreenchange', onFsChange)
      window.removeEventListener('keyup', onKeyUp)
    }
  }, [])

  const handleToggleFullscreen = async () => {
    try {
      const next = await toggleAppFullscreen()
      setIsFullscreen(next)
    } catch {
      // Ignore unsupported fullscreen environments
    }
  }

  const { data: dash } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<any>('/api/v1/dashboard'),
    enabled: !!user,
    refetchInterval: 15000,
  })
  const { data: invs } = useQuery({
    queryKey: ['investigations'],
    queryFn: () => api<{ items: Investigation[] }>('/api/v1/investigations'),
    enabled: !!user && workspaceOpen,
  })

  useEffect(() => {
    try { localStorage.setItem('argus_sidebar_collapsed', collapsed ? '1' : '0') } catch { /* ignore */ }
  }, [collapsed])

  useEffect(() => {
    setMobileOpen(false)
    setWorkspaceOpen(false)
    setNotifOpen(false)
  }, [pathname])

  useEffect(() => {
    if (!narrow) setMobileOpen(false)
  }, [narrow])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMobileOpen(false)
        setWorkspaceOpen(false)
        setNotifOpen(false)
      }
      if (!drawerOpen || event.key !== 'Tab') return
      const targets = Array.from(drawerRef.current?.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled])'
      ) || []).filter((element) => element.getClientRects().length > 0)
      const first = targets[0], last = targets[targets.length - 1]
      if (!first || !last) return
      const focused = document.activeElement
      if (!drawerRef.current?.contains(focused) || (event.shiftKey ? focused === first : focused === last)) {
        event.preventDefault()
        ;(event.shiftKey ? last : first).focus()
      }
    }
    document.addEventListener('keydown', onKey)
    const previousOverflow = document.body.style.overflow
    if (drawerOpen) {
      document.body.style.overflow = 'hidden'
      closeDrawerRef.current?.focus()
    }
    return () => {
      document.removeEventListener('keydown', onKey)
      if (drawerOpen) {
        document.body.style.overflow = previousOverflow
        if (drawerTrigger.current?.getClientRects().length) drawerTrigger.current.focus()
      }
    }
  }, [drawerOpen])

  const alertCount = (dash?.unresolved_contradictions || 0) + (dash?.pending_resolutions || 0) + (dash?.recent_failed_runs?.length || 0)
  const registeredCount = dash?.source_summary?.registered_collectors
  const embeddedAndroid = usesEmbeddedAndroidBackend()
  const initials = useMemo(() => (user?.display_name || user?.email || 'A').slice(0, 1).toUpperCase(), [user])
  const serverCfg = getServerConfig()
  const platform = getPlatformKind()
  const isRemote = serverCfg.mode === 'server'
  const isGuest = Boolean(user?.is_guest)

  const guestDaysLeft = useMemo(() => {
    if (!user?.guest_expires_at) return null
    const ms = new Date(user.guest_expires_at).getTime() - Date.now()
    return Math.max(0, Math.ceil(ms / 86400000))
  }, [user?.guest_expires_at])

  const logout = async () => {
    await logoutSession()
    clear()
    navigate('/login')
  }

  const triggerPwaInstall = async () => {
    if (!installPromptEvent) return
    await installPromptEvent.prompt()
    setInstallPromptEvent(null)
  }

  const visibleSystemNav = useMemo(() => {
    if (!isGuest) return systemNav
    return systemNav.filter((item) => item.path !== '/users' && item.path !== '/audit')
  }, [isGuest])

  const sidebar = <>
    <div className="brand-header-row">
      <Link to="/" className="brand" style={{ padding: 0 }} title="ARGUS Intelligence Platform" onClick={() => setMobileOpen(false)}>
        <ArgusLogoLockup compact={collapsed && !narrow} size={collapsed && !narrow ? 'sm' : 'md'} subtitle="INTELLIGENCE PLATFORM" />
      </Link>
      <button
        type="button"
        className="sidebar-collapse-btn"
        onClick={() => setCollapsed((v) => !v)}
        aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
      >
        {collapsed ? <PanelLeftOpen size={14} /> : <PanelLeftClose size={14} />}
      </button>
    </div>

    <div style={{ position: 'relative' }}>
      <button
        type="button"
        className="workspace-switch"
        aria-expanded={workspaceOpen}
        aria-label="Investigation workspace switcher"
        title="Switch or launch an investigation workspace"
        onClick={() => { setWorkspaceOpen((v) => !v); setNotifOpen(false) }}
      >
        <div className="workspace-symbol"><Radar size={14} /></div>
        <div className="workspace-meta">
          <b>{isGuest ? 'Guest workspace' : 'Personal workspace'}</b>
          <span>{embeddedAndroid ? 'On-device engine' : `${registeredCount ? `${registeredCount} registered · ` : ''}${isRemote ? 'Remote server' : 'Local node'}`}</span>
        </div>
        <ChevronDown size={14} />
      </button>
      {workspaceOpen && (
        <div className="workspace-popover" role="dialog" aria-label="Workspace quick switcher">
          <div className="popover-header">
            <span>Quick switch</span>
            <Link to="/investigations?new=1" className="text-link" onClick={() => { setWorkspaceOpen(false); setMobileOpen(false) }}>
              <Plus size={12} /> New
            </Link>
          </div>
          <div className="popover-list">
            {(invs?.items || []).slice(0, 5).map((item) => (
              <button
                key={item.id}
                type="button"
                className="popover-item"
                onClick={() => { setWorkspaceOpen(false); setMobileOpen(false); navigate(`/investigations/${item.id}`) }}
              >
                <div>
                  <b>{item.title}</b>
                  <small className="mono">{item.target_type}: {item.target}</small>
                </div>
                <Badge>{item.status.replace('_', ' ')}</Badge>
              </button>
            ))}
            {!(invs?.items?.length) && (
              <button type="button" className="popover-item" onClick={() => { setWorkspaceOpen(false); navigate('/investigations?new=1') }}>
                <div><b>Start your first investigation</b><small>Click to enter a domain, IP, email, or handle</small></div>
              </button>
            )}
          </div>
        </div>
      )}
    </div>

    <div className="nav-label">WORKSPACE</div>
    <nav aria-label="Workspace navigation">{nav.map(({ label, path, icon: Icon }) => (
      <NavLink
        key={path}
        to={path}
        end={path === '/'}
        title={label}
        onClick={() => setMobileOpen(false)}
        className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
      >
        <Icon size={17} /><span>{label}</span>
      </NavLink>
    ))}</nav>
    <div className="nav-label nav-label-spaced">MANAGE</div>
    <nav aria-label="Management navigation">{visibleSystemNav.map(({ label, path, icon: Icon }) => (
      <NavLink
        key={path}
        to={path}
        title={label}
        onClick={() => setMobileOpen(false)}
        className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
      >
        <Icon size={17} /><span>{label}</span>
      </NavLink>
    ))}</nav>
    <div className="sidebar-bottom">
      <div className="system-status" title="Backend operational status">
        <span className={`status-dot ${(dash?.task_queue?.running || 0) > 0 ? '' : 'status-neutral'}`} />
        <span>
          {workspaceStatus}
        </span>
        <small>{platform.toUpperCase()}</small>
      </div>
      {isGuest && (
        <button
          type="button"
          className="sidebar-guest-cta"
          onClick={() => { setMobileOpen(false); setShowConvertModal(true) }}
        >
          <UserPlus size={14} /> <span>Save guest work to account</span>
        </button>
      )}
      <button className="user-card" onClick={logout} title={`Sign out (${user?.email || 'Analyst'})`}>
        <div className="avatar">{initials}</div>
        <div className="user-meta"><b>{user?.display_name || 'Analyst'}</b><span>{isGuest ? 'guest session' : (user?.role || 'analyst')}</span></div>
        <LogOut size={15} />
      </button>
    </div>
  </>

  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Skip to main content</a>
    {drawerOpen && <div className="mobile-scrim" aria-hidden="true" onClick={() => setMobileOpen(false)} />}
    <aside ref={drawerRef} id="primary-navigation" role={drawerOpen ? 'dialog' : undefined}
      aria-label="Primary navigation" aria-modal={drawerOpen || undefined} aria-hidden={narrow && !drawerOpen || undefined}
      className={`sidebar ${drawerOpen ? 'mobile-open' : ''} ${collapsed && !narrow ? 'collapsed' : ''}`}>
      {drawerOpen && <button ref={closeDrawerRef} type="button" className="icon-btn drawer-close" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X size={20} /></button>}
      {sidebar}
    </aside>
    <main className={`main-area ${collapsed ? 'sidebar-collapsed' : ''}`} id="main-content" tabIndex={-1}>
      <header className="topbar">
        <div className="mobile-brand">
          <button className="icon-btn menu-btn" aria-label="Open navigation menu" aria-expanded={drawerOpen} aria-controls="primary-navigation" onClick={(event) => { drawerTrigger.current = event.currentTarget; setMobileOpen(true) }}><Menu size={19} /></button>
          <ArgusEyeMark size={22} />
          <span>ARGUS</span>
        </div>
        <div className="breadcrumb"><span>Workspace</span><i>/</i><b>{activeRouteLabel}</b></div>
        <div className="top-actions">
          <form className="global-search" onSubmit={(e) => { e.preventDefault(); navigate(`/search?q=${encodeURIComponent(search)}`) }}>
            <Search size={15} />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search intelligence..." aria-label="Search intelligence" />
            <kbd>↵</kbd>
          </form>
          {installPromptEvent && (
            <Button size="sm" variant="secondary" onClick={triggerPwaInstall} title="Install ARGUS web app">
              Install App
            </Button>
          )}
          <div className="notif-wrapper">
            <button
              type="button"
              className="icon-btn"
              title="Operational alerts & review queue"
              aria-label="Notifications"
              aria-expanded={notifOpen}
              onClick={() => { setNotifOpen((v) => !v); setWorkspaceOpen(false) }}
            >
              <Bell size={17} />
              {alertCount > 0 && <span className="notif-badge-dot" aria-hidden="true" />}
            </button>
            {notifOpen && (
              <div className="notif-popover" role="dialog" aria-label="Operational alerts">
                <div className="popover-header">
                  <span>Operational alerts ({alertCount})</span>
                  <Link to="/modules" className="text-link" onClick={() => setNotifOpen(false)}>Sources</Link>
                </div>
                <div className="popover-list">
                  {(dash?.pending_resolution_items || []).slice(0, 3).map((res: any) => (
                    <button key={`res-${res.id}`} type="button" className="popover-item" onClick={() => { setNotifOpen(false); navigate(`/investigations/${res.investigation_id}`) }}>
                      <div>
                        <b>Match awaiting review ({Math.round(res.confidence * 100)}%)</b>
                        <small>{res.source_value} ↔ {res.target_value}</small>
                      </div>
                      <Badge className="status-warning">Review</Badge>
                    </button>
                  ))}
                  {(dash?.recent_failed_runs || []).slice(0, 3).map((run: any) => (
                    <button key={`run-${run.id}`} type="button" className="popover-item" onClick={() => { setNotifOpen(false); navigate(`/investigations/${run.investigation_id}`) }}>
                      <div>
                        <b>Collector failed: {run.module_id}</b>
                        <small>{run.error_message || run.target_value}</small>
                      </div>
                      <Badge className="status-failed">Failed</Badge>
                    </button>
                  ))}
                  {(dash?.unresolved_contradictions || 0) > 0 && (
                    <button type="button" className="popover-item" onClick={() => { setNotifOpen(false); navigate('/investigations') }}>
                      <div>
                        <b><AlertTriangle size={12} style={{ display: 'inline', verticalAlign: '-2px' }} /> {dash.unresolved_contradictions} unresolved conflict(s)</b>
                        <small>Open investigations to inspect conflicting evidence</small>
                      </div>
                      <Badge className="status-warning">Conflict</Badge>
                    </button>
                  )}
                  {alertCount === 0 && (
                    <div className="empty-inline" style={{ padding: '10px 4px' }}>No pending conflicts, failed collectors, or unreviewed matches.</div>
                  )}
                </div>
              </div>
            )}
          </div>
          {platform === 'windows' && (
            <div className="win-controls" role="group" aria-label="Window controls">
              <button
                type="button"
                className="icon-btn"
                title="Minimize window"
                aria-label="Minimize window"
                onClick={() => { void minimizeDesktopWindow() }}
              >
                <Minus size={15} />
              </button>
              <button
                type="button"
                className="icon-btn"
                title="Maximize or restore window"
                aria-label="Maximize window"
                onClick={() => { void toggleDesktopMaximize() }}
              >
                <Square size={13} />
              </button>
            </div>
          )}
          {platform !== 'android' && (
            <button
              type="button"
              className="icon-btn"
              title={isFullscreen ? 'Exit fullscreen (F11)' : 'Enter fullscreen (F11)'}
              aria-label={isFullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}
              onClick={() => { void handleToggleFullscreen() }}
            >
              {isFullscreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
            </button>
          )}
          <div className="top-avatar" title={user?.display_name || user?.email || 'Analyst'}>{initials}</div>
        </div>
      </header>

      {(hasNetworkWarning || hasBackendWarning || updateAvailable || isGuest) && (
        <div className="status-banner-stack">
          {hasBackendWarning && (
            <div className="status-banner status-banner-warn" role="status">
              <Activity size={14} />
              <span><b>{workspaceStatus}:</b>{' '}{backendDetail || 'ARGUS is checking the backend connection.'}</span>
            </div>
          )}
          {hasNetworkWarning && (
            <div className="status-banner status-banner-warn" role="status">
              <WifiOff size={14} />
              <span>
                <b>{networkStatus === 'offline' ? 'Device is offline' : 'Limited connectivity'}:</b>{' '}
                {isRemote ? 'Internet access and remote server health are checked separately.'
                  : 'Local accounts and saved cases are still available while the local engine is ready.'}
              </span>
            </div>
          )}
          {updateAvailable && (
            <div className="status-banner status-banner-info" role="status">
              <RefreshCw size={14} />
              <span>A newer ARGUS web shell is ready.</span>
              <Button size="sm" variant="secondary" onClick={applyPwaUpdate}>Reload to update</Button>
            </div>
          )}
          {isGuest && (
            <div className="status-banner status-banner-guest" role="status">
              <span>
                <b>Guest workspace</b>
                {guestDaysLeft !== null ? ` · expires in ${guestDaysLeft} day(s)` : ''} · Create an account or sign in to keep work permanently.
              </span>
              <div className="row-actions">
                <Button size="sm" variant="secondary" onClick={() => void downloadInvestigationBundle()}>
                  <Download size={12} /> Export
                </Button>
                <Button size="sm" onClick={() => setShowConvertModal(true)}>
                  <UserPlus size={12} /> Save to Account
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="page-content">{children}</div>
      <footer className="footer">
        <span>ARGUS · {isRemote ? 'Connected Server Node' : 'Local Intelligence Node'}</span>
        <span>Evidence-first OSINT · Provenance-tracked &amp; boundary-guarded</span>
        <Link to="/settings">System &amp; device settings</Link>
      </footer>
    </main>

    <nav className="mobile-bottom-nav" aria-label="Mobile quick navigation">
      <NavLink to="/" end className={({ isActive }) => `mobile-nav-item ${isActive ? 'active' : ''}`}>
        <LayoutDashboard size={18} />
        <span>Overview</span>
      </NavLink>
      <NavLink to="/investigations" className={({ isActive }) => `mobile-nav-item ${isActive ? 'active' : ''}`}>
        <BriefcaseBusiness size={18} />
        <span>Cases</span>
      </NavLink>
      <NavLink to="/graph" className={({ isActive }) => `mobile-nav-item ${isActive ? 'active' : ''}`}>
        <GitFork size={18} />
        <span>Graph</span>
      </NavLink>
      <button
        type="button"
        className={`mobile-nav-item ${drawerOpen ? 'active' : ''}`}
        aria-label="More navigation destinations"
        aria-expanded={drawerOpen}
        aria-controls="primary-navigation"
        onClick={(event) => { drawerTrigger.current = event.currentTarget; setMobileOpen((v) => !v) }}
      >
        <MoreHorizontal size={18} />
        <span>More</span>
      </button>
    </nav>

    {showConvertModal && <GuestConversionModal onClose={() => setShowConvertModal(false)} />}
  </div>
}
