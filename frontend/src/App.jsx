import { lazy, Suspense } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import AppLayout from './layout/AppLayout'
import ProtectedRoute from './components/ProtectedRoute'
import { useAuth } from './auth/useAuth'
import Login from './pages/Login'
import ApiResourcePage from './pages/ApiResourcePage'
const UserManagement = lazy(() => import('./pages/UserManagement'))
const LeadsPage = lazy(() => import('./pages/LeadsPage'))
const LeadDetailPage = lazy(() => import('./pages/LeadDetailPage'))
const TeamQueuesPage = lazy(() => import('./pages/TeamQueuesPage'))
const EtlRunsPage = lazy(() => import('./pages/EtlRunsPage'))
const DataQualityPage = lazy(() => import('./pages/DataQualityPage'))
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))

const Overview = lazy(() => import('./pages/Overview'))

function NotFound() {
  const location = useLocation()
  return <div className="not-found"><span>404</span><h2>Page not found</h2><p>There isn’t a page at <code>{location.pathname}</code>.</p><Link to="/">Return to overview</Link></div>
}

export default function App() {
  const { user } = useAuth()
  const landing = user?.role === 'admin' ? '/' : '/queues'
  return (
    <Suspense fallback={<div className="route-loading">Loading CRM workspace…</div>}><Routes>
      <Route path="login" element={<Login />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route path="leads" element={<LeadsPage />} />
          <Route path="leads/:leadId" element={<LeadDetailPage />} />
          <Route path="queues" element={<TeamQueuesPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route element={<ProtectedRoute adminOnly />}>
            <Route index element={<Suspense fallback={<div className="route-loading">Preparing your overview…</div>}><Overview /></Suspense>} />
            <Route path="lifecycle" element={<ApiResourcePage title="Lifecycle" description="Latest lifecycle classifications and team assignments." endpoint="/lifecycle/" />} />
            <Route path="etl-runs" element={<EtlRunsPage />} />
            <Route path="data-quality" element={<DataQualityPage />} />
            <Route path="analytics" element={<AnalyticsPage />} />
            <Route path="users" element={<UserManagement />} />
          </Route>
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to={user ? landing : '/login'} replace />} />
    </Routes></Suspense>
  )
}
