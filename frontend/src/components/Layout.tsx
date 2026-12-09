import { ReactNode, useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, Bell, Binary, Boxes, BrainCircuit, BriefcaseBusiness, ChevronDown,
  FileText, Fingerprint, GitFork, Globe2, LayoutDashboard, LogOut, MapPin, Menu, PanelLeftClose,
  PanelLeftOpen, Plus, Radar, Search, Settings, Shield, Terminal, Users,
} from 'lucide-react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../store/auth'
import { api, Investigation, setToken } from '../lib/api'
import { ArgusEyeMark, ArgusLogoLockup } from './ArgusBrand'
import { Badge } from './ui/Badge'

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
  const activeRouteLabel = useMemo(() => {
    const found = [...nav, ...systemNav].find((item) => item.path === '/' ? pathname === '/' : pathname.startsWith(item.path))
    return found?.label || 'Workspace detail'
  }, [pathname])
  const [mobileOpen, setMobileOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem('argus_sidebar_collapsed') === '1' } catch { return false }
  })
  const [workspaceOpen, setWorkspaceOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [search, setSearch] = useState('')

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
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMobileOpen(false)
        setWorkspaceOpen(false)
        setNotifOpen(false)
      }
    }
    document.addEventListener('keydown', closeOnEscape)
    if (mobileOpen) {
      document.body.style.overflow = 'hidden'
    } else {
      document.body.style.overflow = ''
    }
    return () => {
      document.removeEventListener('keydown', closeOnEscape)
      document.body.style.overflow = ''
    }
  }, [mobileOpen])

  const alertCount = (dash?.unresolved_contradictions || 0) + (dash?.pending_resolutions || 0) + (dash?.recent_failed_runs?.length || 0)
  const registeredCount = dash?.source_summary?.registered_collectors ?? 38
  const initials = useMemo(() => (user?.display_name || user?.email || 'A').slice(0, 1).toUpperCase(), [user])
  const logout = async () => {
    try {
      await api('/api/v1/auth/logout', { method: 'POST' })
    } catch {
      // Always clear local state; if offline, server-side expiry still applies.
    } finally {
      setToken(null)
      clear()
      navigate('/login')
    }
  }
  const sidebar = <>
    <div className="brand-header-row">
      <Link to="/" className="brand" style={{ padding: 0 }} title="ARGUS Intelligence Platform" onClick={() => setMobileOpen(false)}>
        <ArgusLogoLockup compact={collapsed} size={collapsed ? 'sm' : 'md'} subtitle="INTELLIGENCE PLATFORM" />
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
        <div className="workspace-meta"><b>Personal workspace</b><span>{registeredCount} collectors · Local SQLite</span></div>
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
    <nav aria-label="Management navigation">{systemNav.map(({ label, path, icon: Icon }) => (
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
      <div className="system-status" title="Local node operational status">
        <span className={`status-dot ${(dash?.task_queue?.running || 0) > 0 ? '' : 'status-neutral'}`} />
        <span>{(dash?.task_queue?.running || 0) > 0 ? `${dash.task_queue.running} task(s) running` : 'Local instance'}</span>
        <small>LOCAL</small>
      </div>
      <button className="user-card" onClick={logout} title={`Sign out (${user?.email || 'Analyst'})`}>
        <div className="avatar">{initials}</div>
        <div className="user-meta"><b>{user?.display_name || 'Analyst'}</b><span>{user?.role || 'analyst'}</span></div>
        <LogOut size={15} />
      </button>
    </div>
  </>

  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Skip to main content</a>
    {mobileOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
    <aside id="primary-navigation" className={`sidebar ${mobileOpen ? 'mobile-open' : ''} ${collapsed ? 'collapsed' : ''}`}>{sidebar}</aside>
    <main className={`main-area ${collapsed ? 'sidebar-collapsed' : ''}`} id="main-content" tabIndex={-1}>
      <header className="topbar">
        <div className="mobile-brand">
          <button className="icon-btn menu-btn" aria-label="Open navigation menu" aria-expanded={mobileOpen} aria-controls="primary-navigation" onClick={() => setMobileOpen(true)}><Menu size={19} /></button>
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
          <div className="top-avatar" title={user?.display_name || user?.email || 'Analyst'}>{initials}</div>
        </div>
      </header>
      <div className="page-content">{children}</div>
      <footer className="footer">
        <span>ARGUS · Local Intelligence Node</span>
        <span>Evidence-first OSINT · Provenance-tracked &amp; boundary-guarded</span>
        <Link to="/settings">System configuration</Link>
      </footer>
    </main>
  </div>
}
