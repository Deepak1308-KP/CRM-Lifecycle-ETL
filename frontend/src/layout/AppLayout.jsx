import { useEffect, useState } from 'react'
import { Outlet } from 'react-router-dom'
import Sidebar from '../components/Sidebar'
import Topbar from '../components/Topbar'
import { useAuth } from '../auth/useAuth'
import { apiRequest } from '../auth/api'

export default function AppLayout() {
  const { user, updateUser } = useAuth()
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [theme, setTheme] = useState(() => window.localStorage.getItem('crm-theme') || 'light')

  useEffect(() => {
    window.localStorage.setItem('crm-theme', theme)
  }, [theme])

  useEffect(() => {
    if (!user?.preferences?.theme) return undefined
    const syncTheme = window.setTimeout(() => setTheme(user.preferences.theme), 0)
    return () => window.clearTimeout(syncTheme)
  }, [user?.id, user?.preferences?.theme])

  const toggleTheme = async () => {
    const previous = theme
    const next = previous === 'light' ? 'dark' : 'light'
    setTheme(next)
    try { updateUser(await apiRequest('/auth/settings/', { method: 'PATCH', body: JSON.stringify({ theme: next }) })) }
    catch { setTheme(previous) }
  }
  const closeMobileNav = () => setMobileOpen(false)

  return (
    <div className={`app-shell theme-${theme} ${collapsed ? 'app-shell--collapsed' : ''}`}>
      <Sidebar
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onToggle={() => setCollapsed((value) => !value)}
        onNavigate={closeMobileNav}
      />
      <div className="main-column">
        <Topbar
          onSidebarToggle={() => setMobileOpen((value) => !value)}
          theme={theme}
          onThemeToggle={toggleTheme}
        />
        <main className="main-content"><Outlet /></main>
        <footer className="app-footer"><span>© 2026 Furnishka, Inc.</span><span><i /> Lifecycle operations, made clearer.</span></footer>
      </div>
    </div>
  )
}
