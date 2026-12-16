import { NavLink } from 'react-router-dom'
import { PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { navigationItems } from '../data/navigation'
import { useAuth } from '../auth/useAuth'

export default function Sidebar({ collapsed, mobileOpen, onToggle, onNavigate }) {
  const { user } = useAuth()
  const visibleItems = navigationItems.filter(({ path }) => user?.role === 'admin' || ['/leads', '/queues', '/settings'].includes(path))
  return (
    <>
      {mobileOpen && <button className="sidebar-scrim" aria-label="Close navigation" onClick={onNavigate} />}
      <aside className={`sidebar ${collapsed ? 'sidebar--collapsed' : ''} ${mobileOpen ? 'sidebar--mobile-open' : ''}`}>
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true"><span>F</span></div>
          {!collapsed && <div className="brand-copy"><strong>Furnishka</strong><span>Lifecycle CRM</span></div>}
          <button className="icon-button sidebar-collapse" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={onToggle}>
            {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
          </button>
        </div>

        <nav className="sidebar-nav" aria-label="Main navigation">
          {visibleItems.map(({ label, path, icon: Icon }) => (
            <NavLink key={path} to={path} end={path === '/'} onClick={onNavigate}
              title={collapsed ? label : undefined}
              className={({ isActive }) => `nav-link ${isActive ? 'nav-link--active' : ''}`}>
              <Icon size={18} strokeWidth={1.8} />
              {!collapsed && <span>{label}</span>}
            </NavLink>
          ))}
        </nav>

        {!collapsed && (
          <div className="sidebar-bottom">
            <div className="workspace-card">
              <div className="workspace-icon">F</div>
              <div className="workspace-copy"><strong>Furnishka Inc.</strong><span>Enterprise workspace</span></div>
              <span className="online-dot" />
            </div>
            <div className="sidebar-footer">Customer lifecycle workspace</div>
          </div>
        )}
      </aside>
    </>
  )
}
