import { useEffect, useState } from 'react'
import { ArrowUpRight, CalendarDays, RefreshCw } from 'lucide-react'
import { Link } from 'react-router-dom'
import MetricCard from '../components/MetricCard'
import RecentActivity from '../components/RecentActivity'
import RecentRunsTable from '../components/RecentRunsTable'
import { LifecycleChart, TeamWorkloadChart } from '../components/ChartCard'
import LifecycleGreeting from '../components/LifecycleGreeting'
import { apiRequest } from '../auth/api'

export default function Overview() {
  const [payload, setPayload] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    apiRequest('/dashboard/').then((data) => { if (active) setPayload(data) })
      .catch((cause) => { if (active) setError(cause.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  const stats = payload?.dashboard
  const snapshotDate = payload?.snapshot?.business_as_of_date
  const metrics = stats ? [
    { label: 'Total leads', value: Number(stats.metrics.total_leads || 0).toLocaleString(), caption: 'in the current routing snapshot', tone: 'teal', icon: 'users' },
    { label: 'Actionable leads', value: Number(stats.metrics.actionable_leads || 0).toLocaleString(), caption: 'eligible for team follow-up', tone: 'blue', icon: 'target' },
    { label: 'Suppressed leads', value: Number(stats.metrics.suppressed_leads || 0).toLocaleString(), caption: 'excluded from actionable queues', tone: 'amber', icon: 'shield' },
    { label: 'High priority', value: Number(stats.metrics.high_priority_leads || 0).toLocaleString(), caption: 'P0 actionable assignments', tone: 'rose', icon: 'alert' },
  ] : []

  return (
    <div className="overview-page">
      <section className="welcome-row">
        <div>
          <LifecycleGreeting />
        </div>
        <div className="welcome-actions"><span className="snapshot-date"><CalendarDays size={15} />{snapshotDate || 'No successful snapshot'}</span></div>
      </section>

      {loading && <section className="panel resource-message" aria-live="polite">Loading the latest warehouse snapshot…</section>}
      {!loading && error && <section className="panel dashboard-state" role="alert"><p>{error}</p><button className="secondary-button" onClick={() => window.location.reload()}><RefreshCw size={14} /> Retry</button></section>}
      {!loading && !error && !payload?.snapshot && <section className="panel dashboard-state"><h3>No successful ETL snapshot</h3><p>Dashboard metrics appear after a successful ETL run is recorded.</p></section>}
      {!loading && !error && payload?.snapshot && <>
        <section className="metric-grid" aria-label="Lifecycle metrics">
          {metrics.map((metric) => <MetricCard key={metric.label} metric={metric} />)}
        </section>
        <section className="quality-strip">
          <span><strong>Data quality</strong> {Number(stats.quality.field_rejects).toLocaleString()} field rejects</span>
          <span>{Number(stats.quality.orphan_rows).toLocaleString()} orphan child records quarantined</span>
          <Link to="/data-quality">Review records <ArrowUpRight size={13} /></Link>
        </section>
        <section className="chart-grid">
          <LifecycleChart data={stats.lifecycle_distribution} total={stats.metrics.total_leads} snapshotDate={snapshotDate} />
          <TeamWorkloadChart data={stats.team_workload} snapshotDate={snapshotDate} />
        </section>
        <section className="bottom-grid">
          <RecentRunsTable runs={stats.recent_runs || []} />
          <RecentActivity items={stats.recent_activity || []} />
        </section>
        <div className="data-note"><span><ArrowUpRight size={13} />Warehouse snapshot</span><span>Run {payload.snapshot.run_id} · Routing {payload.snapshot.routing_version} · Scoring {payload.snapshot.scoring_version}</span></div>
      </>}
    </div>
  )
}
