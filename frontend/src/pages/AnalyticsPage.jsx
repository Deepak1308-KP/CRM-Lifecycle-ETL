import { useEffect, useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiRequest } from '../auth/api'
import { LifecycleChart, TeamWorkloadChart } from '../components/ChartCard'

function ResultTable({ title, rows, columns }) {
  return <section className="panel detail-section"><div className="panel-header"><div><h2>{title}</h2><p>{rows?.length || 0} rows from the warehouse query</p></div></div>{!rows?.length ? <div className="empty-inline">No results for the selected successful snapshot.</div> : <div className="table-scroll"><table className="resource-table"><thead><tr>{columns.map(([field, label]) => <th key={field}>{label}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={row.ticket_id || row.source || row.lifecycle_stage || index}>{columns.map(([field]) => <td key={field}>{row[field] ?? '—'}</td>)}</tr>)}</tbody></table></div>}</section>
}

export default function AnalyticsPage() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    apiRequest('/analytics/summary/').then((result) => { if (active) setData(result) })
      .catch((cause) => { if (active) setError(cause.message) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])
  const stages = useMemo(() => (data?.query_1 || []).filter((row) => row.lifecycle_stage !== 'TOTAL').map((row) => ({ name: row.lifecycle_stage, value: Number(row.lead_count || 0) })), [data])
  const workload = useMemo(() => {
    const teams = new Map()
    for (const row of data?.query_2 || []) {
      const item = teams.get(row.assigned_team) || { team: row.assigned_team, actionable: 0, suppressed: 0 }
      item.actionable += Number(row.actionable_leads || 0)
      item.suppressed += Number(row.suppressed_leads || 0)
      teams.set(row.assigned_team, item)
    }
    return [...teams.values()]
  }, [data])
  const sources = useMemo(() => (data?.query_4 || []).map((row) => ({ source: row.source || '(unspecified)', conversion: Number(row.conversion_share_pct || 0) })), [data])
  const renewal = data?.query_3?.[0]

  return <section className="resource-page">
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> ASSIGNMENT ANALYTICS</span><h2>Analytics</h2><p>Results from the existing MySQL analytics queries.</p></div><span className="snapshot-badge">{data?.snapshot?.business_as_of_date || 'No snapshot'}</span></div>
    {loading && <div className="panel resource-message">Running snapshot analytics…</div>}
    {error && <div className="login-error" role="alert">{error}</div>}
    {!loading && !error && !data?.snapshot && <div className="panel resource-message">No successful ETL snapshot is available.</div>}
    {!loading && !error && data?.snapshot && <>
      <div className="analytics-highlight-grid"><article className="panel"><span>Customers in renewal window</span><strong>{Number(renewal?.customers_in_renewal_window || 0).toLocaleString()}</strong><small>Inclusive configured SQL window</small></article><article className="panel"><span>Renewal-window customer value</span><strong>${Number(renewal?.total_customer_lifetime_value || 0).toLocaleString()}</strong><small>Order amount sum per customer</small></article><article className="panel"><span>Qualified lead sources</span><strong>{sources.length}</strong><small>Conversion rates per existing SQL query</small></article></div>
      <div className="chart-grid"><LifecycleChart data={stages} total={stages.reduce((sum, row) => sum + row.value, 0)} snapshotDate={data.snapshot.business_as_of_date} /><TeamWorkloadChart data={workload} snapshotDate={data.snapshot.business_as_of_date} /></div>
      <section className="panel chart-panel source-chart-panel"><div className="panel-header"><div><h2>Lead-source conversion share</h2><p>SQL-or-better definition from Query 4 in analytics.sql</p></div></div><div className="source-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={sources} margin={{ top: 8, right: 16, left: 4, bottom: 50 }}><CartesianGrid vertical={false} stroke="var(--chart-grid)" /><XAxis dataKey="source" angle={-20} textAnchor="end" interval={0} height={60} tick={{ fill: 'var(--muted-strong)', fontSize: 10 }} /><YAxis unit="%" tick={{ fill: 'var(--muted)', fontSize: 10 }} /><Tooltip formatter={(value) => [`${value}%`, 'Conversion share']} /><Bar dataKey="conversion" name="Conversion share" fill="#176B63" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div></section>
      <ResultTable title="Lead-source conversion" rows={data.query_4} columns={[["source_rank", "Rank"], ["source", "Source"], ["total_leads", "Total leads"], ["converted_leads", "SQL or better"], ["conversion_share_pct", "Share (%)"]]} />
      <ResultTable title="High-severity unresolved tickets by customer value" rows={data.query_5} columns={[["customer_value_rank", "Rank"], ["ticket_id", "Ticket"], ["lead_id", "Lead"], ["severity", "Severity"], ["status", "Status"], ["customer_lifetime_value", "Customer value"]]} />
      <details className="panel analytics-assumptions"><summary>Query definitions and assumptions</summary><p>Renewal-window value uses the existing Query 3 CLV proxy and inclusive 90-day window. Lead-source SQL-or-better qualification and unresolved-ticket states follow Query 4 and Query 5 in <code>sql/analytics.sql</code>. This view runs those queries against the latest successful run’s date and scoring/routing versions.</p></details>
    </>}
  </section>
}
