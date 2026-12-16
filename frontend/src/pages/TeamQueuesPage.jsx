import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import { apiRequest } from '../auth/api'
import { useAuth } from '../auth/useAuth'
import LifecycleGreeting from '../components/LifecycleGreeting'

export default function TeamQueuesPage() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const [payload, setPayload] = useState(null)
  const [teams, setTeams] = useState([])
  const [filters, setFilters] = useState({ team: params.get('team') || '', priority: params.get('priority') || '', search: params.get('search') || '' })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const query = params.toString()
  useEffect(() => {
    let active = true
    apiRequest(`/queues/${query ? `?${query}` : ''}`).then((data) => { if (active) setPayload(data) })
      .catch((cause) => { if (active) setError(cause.message) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [query])
  useEffect(() => {
    if (user?.role !== 'admin') return
    apiRequest('/teams/').then((data) => setTeams(data)).catch(() => {})
  }, [user?.role])
  function submit(event) {
    event.preventDefault()
    const next = new URLSearchParams()
    Object.entries(filters).forEach(([key, value]) => { if (value) next.set(key, value) })
    next.set('page', '1'); setLoading(true); setError(''); setParams(next)
  }
  const page = payload?.page || Number(params.get('page') || 1)
  function pageTo(value) { const next = new URLSearchParams(params); next.set('page', String(value)); setLoading(true); setParams(next) }
  const summary = payload?.summary || []
  const actionable = summary.reduce((sum, row) => sum + Number(row.lead_count || 0), 0)
  const p0 = summary.filter((row) => row.priority === 'P0').reduce((sum, row) => sum + Number(row.lead_count || 0), 0)
  const teamCount = new Set(summary.map((row) => row.assigned_team)).size

  return <section className="resource-page">
    <section className="welcome-row queue-welcome"><LifecycleGreeting /></section>
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> ACTIONABLE WORK</span><h2>Team Queues</h2><p>{user?.role === 'admin' ? 'Review actionable leads across teams.' : `Actionable leads assigned to ${user?.team?.name}.`}</p></div><span className="snapshot-badge">{payload?.snapshot?.business_as_of_date || 'No snapshot'}</span></div>
    <div className="queue-metrics"><article className="panel"><span>Actionable assignments</span><strong>{actionable.toLocaleString()}</strong></article><article className="panel"><span>P0 priority</span><strong>{p0.toLocaleString()}</strong></article><article className="panel"><span>Teams represented</span><strong>{teamCount.toLocaleString()}</strong></article></div>
    <form className="filter-bar" onSubmit={submit}>
      <label className="filter-search"><Search size={15} /><input placeholder="Search queue" value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} /></label>
      {user?.role === 'admin' && <select aria-label="Assigned team" value={filters.team} onChange={(event) => setFilters({ ...filters, team: event.target.value })}><option value="">All teams</option>{teams.map((team) => <option key={team.id} value={team.name}>{team.name}</option>)}</select>}
      <select aria-label="Priority" value={filters.priority} onChange={(event) => setFilters({ ...filters, priority: event.target.value })}><option value="">All priorities</option>{['P0', 'P1', 'P2', 'P3'].map((priority) => <option key={priority}>{priority}</option>)}</select>
      <button className="primary-button">Filter queue</button>
    </form>
    <section className="panel resource-panel">
      {loading ? <div className="resource-message">Loading assigned queue…</div> : error ? <div className="resource-message resource-error" role="alert">{error}</div> : !payload?.results?.length ? <div className="resource-message">No actionable leads are assigned to this view.</div> : <div className="table-scroll"><table className="resource-table leads-table"><thead><tr><th>Lead</th><th>Lifecycle</th><th>Priority</th><th>Score</th><th>Team</th><th>Routing reason</th></tr></thead><tbody>{payload.results.map((lead) => <tr key={lead.lead_id}><td><Link className="lead-primary" to={`/leads/${encodeURIComponent(lead.lead_id)}`}><strong>{[lead.first_name, lead.last_name].filter(Boolean).join(' ') || lead.lead_id}</strong><small>{lead.company || lead.email || lead.lead_id}</small></Link></td><td>{lead.lifecycle_stage}</td><td><span className={`priority-tag priority-tag--${lead.priority?.toLowerCase()}`}>{lead.priority}</span></td><td>{lead.lead_score}</td><td>{lead.assigned_team}</td><td>{lead.routing_reason}</td></tr>)}</tbody></table></div>}
      {!loading && !error && payload && <div className="pagination-row"><span>{payload.count} actionable lead(s) · Page {page} of {Math.max(payload.total_pages, 1)}</span><div><button className="secondary-button" disabled={page <= 1} onClick={() => pageTo(page - 1)}>Previous</button><button className="secondary-button" disabled={page >= payload.total_pages} onClick={() => pageTo(page + 1)}>Next</button></div></div>}
    </section>
  </section>
}
