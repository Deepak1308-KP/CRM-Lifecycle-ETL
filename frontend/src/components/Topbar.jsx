import { useCallback, useEffect, useRef, useState } from 'react'
import { Bell, CheckCheck, ChevronDown, LoaderCircle, Menu, Moon, Search, Sun } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import { navigationItems } from '../data/navigation'
import { useAuth } from '../auth/useAuth'
import { apiRequest } from '../auth/api'

function notificationTime(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

export default function Topbar({ onSidebarToggle, theme, onThemeToggle }) {
  const [profileOpen, setProfileOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [results, setResults] = useState([])
  const [searchOpen, setSearchOpen] = useState(false)
  const [searchLoading, setSearchLoading] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [searchResultsTerm, setSearchResultsTerm] = useState('')
  const [searchErrorTerm, setSearchErrorTerm] = useState('')
  const [activeResult, setActiveResult] = useState(0)
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [notifications, setNotifications] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [notificationLoading, setNotificationLoading] = useState(false)
  const [notificationError, setNotificationError] = useState('')
  const { user, logout } = useAuth()
  const [logoutError, setLogoutError] = useState('')
  const profileRef = useRef(null)
  const searchRef = useRef(null)
  const searchInputRef = useRef(null)
  const notificationRef = useRef(null)
  const location = useLocation()
  const navigate = useNavigate()
  const currentPage = navigationItems.find((item) => item.path === location.pathname)
    ?? (location.pathname.startsWith('/leads/') ? navigationItems.find((item) => item.path === '/leads') : null)
    ?? navigationItems[0]

  useEffect(() => {
    function closeOnOutsideClick(event) {
      if (profileRef.current && !profileRef.current.contains(event.target)) setProfileOpen(false)
      if (searchRef.current && !searchRef.current.contains(event.target)) setSearchOpen(false)
      if (notificationRef.current && !notificationRef.current.contains(event.target)) setNotificationsOpen(false)
    }
    function shortcut(event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        searchInputRef.current?.focus()
        setSearchOpen(true)
      }
    }
    document.addEventListener('pointerdown', closeOnOutsideClick)
    document.addEventListener('keydown', shortcut)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsideClick)
      document.removeEventListener('keydown', shortcut)
    }
  }, [])

  useEffect(() => {
    const term = search.trim()
    if (term.length < 2) return undefined
    let active = true
    const timer = window.setTimeout(() => {
      setSearchLoading(true)
      setSearchError('')
      apiRequest(`/search/?q=${encodeURIComponent(term)}`).then((payload) => {
        if (!active) return
        setResults(payload.results || [])
        setSearchResultsTerm(term)
        setActiveResult(0)
      }).catch((error) => {
        if (active) { setSearchError(error.message || 'Search is unavailable.'); setSearchErrorTerm(term) }
      }).finally(() => { if (active) setSearchLoading(false) })
    }, 250)
    return () => { active = false; window.clearTimeout(timer) }
  }, [search])

  const loadNotifications = useCallback(async () => {
    setNotificationLoading(true)
    setNotificationError('')
    try {
      const payload = await apiRequest('/notifications/')
      setNotifications(payload.results || [])
      setUnreadCount(Number(payload.unread_count || 0))
    } catch (error) {
      setNotificationError(error.message || 'Notifications are unavailable.')
    } finally {
      setNotificationLoading(false)
    }
  }, [])

  useEffect(() => {
    const initial = window.setTimeout(loadNotifications, 0)
    const timer = window.setInterval(loadNotifications, 30_000)
    return () => { window.clearTimeout(initial); window.clearInterval(timer) }
  }, [loadNotifications, user?.id])

  const openLead = (lead) => {
    setSearchOpen(false)
    setSearch('')
    navigate(`/leads/${encodeURIComponent(lead.lead_id)}`)
  }

  const onSearchKeyDown = (event) => {
    if (event.key === 'Escape') { setSearchOpen(false); searchInputRef.current?.blur(); return }
    if (!searchOpen || !results.length) return
    if (event.key === 'ArrowDown') { event.preventDefault(); setActiveResult((index) => (index + 1) % results.length) }
    if (event.key === 'ArrowUp') { event.preventDefault(); setActiveResult((index) => (index - 1 + results.length) % results.length) }
    if (event.key === 'Enter') { event.preventDefault(); openLead(results[activeResult]) }
  }

  const markRead = async (item) => {
    if (item.read) return
    try {
      const updated = await apiRequest(`/notifications/${item.id}/read/`, { method: 'POST' })
      setNotifications((items) => items.map((entry) => entry.id === item.id ? updated : entry))
      setUnreadCount((count) => Math.max(0, count - 1))
    } catch (error) { setNotificationError(error.message || 'Could not update notification.') }
  }

  const markAllRead = async () => {
    try {
      await apiRequest('/notifications/read-all/', { method: 'POST' })
      setNotifications((items) => items.map((item) => ({ ...item, read: true, read_at: new Date().toISOString() })))
      setUnreadCount(0)
    } catch (error) { setNotificationError(error.message || 'Could not update notifications.') }
  }

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button className="icon-button mobile-menu-button" onClick={onSidebarToggle} aria-label="Open navigation"><Menu size={20} /></button>
        <div className="page-heading"><h1>{currentPage.label}</h1></div>
      </div>

      <div className="topbar-actions">
        <div className="global-search" ref={searchRef}>
          <label className="search-box">
            <Search size={16} />
            <input ref={searchInputRef} aria-label="Search CRM leads" aria-expanded={searchOpen} aria-controls="global-search-results"
              aria-activedescendant={searchOpen && results[activeResult] ? `search-result-${activeResult}` : undefined}
              placeholder="Search leads..." value={search} onChange={(event) => { setSearch(event.target.value); setSearchOpen(true) }}
              onFocus={() => setSearchOpen(true)} onKeyDown={onSearchKeyDown} />
            <kbd>⌘ K</kbd>
          </label>
          {searchOpen && search.trim().length >= 2 && <div className="topbar-popover search-popover" id="global-search-results" role="listbox" aria-label="Lead search results">
            {searchLoading && <div className="popover-state"><LoaderCircle className="spin" size={16} /> Searching CRM records…</div>}
            {!searchLoading && searchErrorTerm === search.trim() && <div className="popover-state popover-error" role="alert">{searchError}</div>}
            {!searchLoading && searchErrorTerm !== search.trim() && searchResultsTerm === search.trim() && results.length === 0 && <div className="popover-state">No matching leads found.</div>}
            {!searchLoading && searchErrorTerm !== search.trim() && searchResultsTerm === search.trim() && results.map((lead, index) => <button type="button" key={lead.lead_id}
              id={`search-result-${index}`} role="option" aria-selected={index === activeResult}
              className={`search-result ${index === activeResult ? 'search-result--active' : ''}`}
              onMouseEnter={() => setActiveResult(index)} onClick={() => openLead(lead)}>
              <span className="search-result-avatar">{(lead.first_name || lead.email || '?').slice(0, 1).toUpperCase()}</span>
              <span className="search-result-main"><strong>{[lead.first_name, lead.last_name].filter(Boolean).join(' ') || lead.email || lead.lead_id}</strong><small>{lead.company || lead.email || lead.lead_id}</small></span>
              <span className="search-result-meta"><strong>{lead.lifecycle_stage}</strong><small>{lead.assigned_team}</small></span>
            </button>)}
          </div>}
        </div>
        <div className="notification-wrap" ref={notificationRef}>
          <button className="icon-button notification-button" aria-label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ''}`}
            aria-expanded={notificationsOpen} onClick={() => { const open = !notificationsOpen; setNotificationsOpen(open); if (open) loadNotifications() }}>
            <Bell size={18} />{unreadCount > 0 && <span className="notification-count">{unreadCount > 99 ? '99+' : unreadCount}</span>}
          </button>
          {notificationsOpen && <section className="topbar-popover notification-popover" aria-label="Notifications">
            <div className="notification-head"><div><strong>Notifications</strong><small>{unreadCount} unread</small></div>
              <button type="button" className="text-action" onClick={markAllRead} disabled={!unreadCount}><CheckCheck size={14} /> Mark all read</button></div>
            {notificationLoading && <div className="popover-state"><LoaderCircle className="spin" size={16} /> Loading notifications…</div>}
            {!notificationLoading && notificationError && <div className="popover-state popover-error" role="alert">{notificationError}</div>}
            {!notificationLoading && !notificationError && notifications.length === 0 && <div className="popover-state notification-empty"><Bell size={19} /><strong>You’re all caught up</strong><span>New ETL, data quality, and queue updates will appear here.</span></div>}
            {!notificationLoading && !notificationError && <div className="notification-list">{notifications.map((item) => <button type="button" key={item.id}
              className={`notification-item ${item.read ? '' : 'notification-item--unread'}`} onClick={() => markRead(item)}>
              <span className="notification-unread-dot" />
              <span className="notification-copy"><strong>{item.title}</strong><span>{item.description}</span><small>{notificationTime(item.created_at)}</small></span>
            </button>)}</div>}
          </section>}
        </div>
        <span className="topbar-divider" />
        <button className="icon-button theme-button" onClick={onThemeToggle} aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}>
          {theme === 'light' ? <Moon size={17} /> : <Sun size={17} />}
        </button>
        <div className="profile-wrap" ref={profileRef}>
          <button className="profile-button" onClick={() => setProfileOpen((open) => !open)} aria-expanded={profileOpen}>
            <span className="avatar">{(user?.name || user?.email || 'U').slice(0, 2).toUpperCase()}</span>
            <span className="profile-label"><strong>{user?.name || user?.email}</strong><small>{user?.role === 'admin' ? 'Admin' : `Team User · ${user?.team?.name || 'Unassigned'}`}</small></span>
            <ChevronDown size={15} className={profileOpen ? 'chevron-up' : ''} />
          </button>
          {profileOpen && <div className="profile-menu">
            <div className="profile-menu-head"><span className="avatar avatar--large">{(user?.name || user?.email || 'U').slice(0, 2).toUpperCase()}</span><span><strong>{user?.name || user?.email}</strong><small>{user?.email} · {user?.role === 'admin' ? 'Admin' : `Team User · ${user?.team?.name || 'Unassigned'}`}</small></span></div>
            {logoutError && <small className="logout-error">{logoutError}</small>}
            <div className="profile-menu-divider" />
            <button onClick={() => { setProfileOpen(false); navigate('/settings') }}>Settings</button>
            <button onClick={async () => { try { await logout() } catch (error) { setLogoutError(error.message) } }}>Sign out</button>
          </div>}
        </div>
      </div>
    </header>
  )
}
