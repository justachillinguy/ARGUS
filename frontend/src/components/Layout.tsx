import { ReactNode, useEffect, useMemo, useState } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { Activity, Binary, Boxes, BrainCircuit, BriefcaseBusiness, ChevronDown, FileText, Fingerprint, GitFork, Globe2, LayoutDashboard, LogOut, Menu, Search, Settings, Shield, Terminal, Users, Radar } from 'lucide-react'
import { useAuth } from '../store/auth'
import { api, setToken } from '../lib/api'

const nav = [
  { label: 'Overview', path: '/', icon: LayoutDashboard },
  { label: 'Investigations', path: '/investigations', icon: BriefcaseBusiness },
  { label: 'Intelligence engine', path: '/intelligence', icon: Binary },
  { label: 'Intelligence graph', path: '/graph', icon: GitFork },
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
  const [search, setSearch] = useState('')
  useEffect(() => {
    if (!mobileOpen) return
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') setMobileOpen(false) }
    document.addEventListener('keydown', closeOnEscape)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', closeOnEscape)
      document.body.style.overflow = ''
    }
  }, [mobileOpen])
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
    <div className="brand"><div className="brand-mark"><img src="/argus-mark.svg" alt="" aria-hidden="true" /></div><div><b>ARGUS</b><span>INTELLIGENCE PLATFORM</span></div></div>
    <div className="workspace-switch"><div className="workspace-symbol">A</div><div className="workspace-meta"><b>Personal workspace</b><span>Local instance</span></div><ChevronDown size={14} /></div>
    <div className="nav-label">WORKSPACE</div>
    <nav aria-label="Workspace navigation">{nav.map(({ label, path, icon: Icon }) => <NavLink key={path} to={path} end={path === '/'} onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}><Icon size={17} /><span>{label}</span></NavLink>)}</nav>
    <div className="nav-label nav-label-spaced">MANAGE</div>
    <nav aria-label="Management navigation">{systemNav.map(({ label, path, icon: Icon }) => <NavLink key={path} to={path} onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}><Icon size={17} /><span>{label}</span></NavLink>)}</nav>
    <div className="sidebar-bottom"><div className="system-status"><span className="status-dot status-neutral" /><span>Local instance</span><small>LOCAL</small></div><button className="user-card" onClick={logout}><div className="avatar">{initials}</div><div className="user-meta"><b>{user?.display_name || 'Analyst'}</b><span>{user?.role || 'analyst'}</span></div><LogOut size={15} /></button></div>
  </>
  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Skip to main content</a>
    {mobileOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
    <aside id="primary-navigation" className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>{sidebar}</aside>
    <main className="main-area" id="main-content" tabIndex={-1}>
      <header className="topbar"><div className="mobile-brand"><button className="icon-btn menu-btn" aria-label="Open navigation menu" aria-expanded={mobileOpen} aria-controls="primary-navigation" onClick={() => setMobileOpen(true)}><Menu size={19}/></button><span>ARGUS</span></div><div className="breadcrumb"><span>Workspace</span><i>/</i><b>{activeRouteLabel}</b></div><div className="top-actions"><form className="global-search" onSubmit={(e) => { e.preventDefault(); navigate(`/search?q=${encodeURIComponent(search)}`) }}><Search size={15}/><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search intelligence..."/><kbd>↵</kbd></form><div className="top-avatar">{initials}</div></div></header>
      <div className="page-content">{children}</div>
      <footer className="footer"><span>ARGUS · local instance</span><span>Evidence-first intelligence · Local instance</span><span>Local documentation included</span></footer>
    </main>
  </div>
}
