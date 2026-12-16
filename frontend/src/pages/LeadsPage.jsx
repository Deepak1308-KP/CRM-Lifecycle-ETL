import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import { apiRequest } from '../auth/api'
import { useAuth } from '../auth/useAuth'

const stages = ['New Lead / MQL', 'SQL', 'Enterprise Opportunity', 'Customer Onboarding', 'Active Customer', 'Support Escalation', 'Renewal Due', 'Churned / Lost', 'Dormant Lead']

export default function LeadsPage() {
  const { user } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [teams, setTeams] = useState([])
  const [filters, setFilters] = useState({ search: searchParams.get('search') || '', stage: searchParams.get('stage') || '', priority: searchParams.get('priority') || '', team: searchParams.get('team') || '' })
  const query = searchParams.toString()

  useEffect(() => {
    let active = true
    apiRequest(`/leads/${query ? `?${query}` : ''}`).then((result) => { if (active) setData(result) })
      .catch((cause) => { if (active) setError(cause.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [query])
  useEffect(() => {
    if (user?.role === 'admin') apiRequest('/teams/').then(setTeams).catch(() => {})
  }, [user?.role])

  function applyFilters(event) {
    event.preventDefault()
    const params = new URLSearchParams()
    Object.entries(filters).forEach(([key, value]) => { if (value && (key !== 'team' || user?.role === 'admin')) params.set(key, value) })
    params.set('page', '1')
    setLoading(true); setError('')
    setSearchParams(params)
  }

  const page = data?.page || Number(searchParams.get('page') || 1)
  const pages = data?.total_pages || 0
  function changePage(next) { const params = new URLSearchParams(searchParams); params.set('page', String(next)); setLoading(true); setSearchParams(params) }

  return <section className="resource-page">
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> CRM RECORDS</span><h2>Leads</h2><p>Canonical leads from the latest successful routing snapshot{data?.snapshot ? ` · ${data.snapshot.business_as_of_date}` : ''}</p></div><span className="snapshot-badge">{user?.role === 'admin' ? 'All teams' : user?.team?.name}</span></div>
    <form className="filter-bar" onSubmit={applyFilters}>
      <label className="filter-search"><Search size={15} /><input value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} placeholder="Search name, company, email or lead ID" /></label>
      <select aria-label="Lifecycle stage" value={filters.stage} onChange={(event) => setFilters({ ...filters, stage: event.target.value })}><option value="">All stages</option>{stages.map((stage) => <option key={stage}>{stage}</option>)}</select>
      <select aria-label="Priority" value={filters.priority} onChange={(event) => setFilters({ ...filters, priority: event.target.value })}><option value="">All priorities</option>{['P0', 'P1', 'P2', 'P3'].map((priority) => <option key={priority}>{priority}</option>)}</select>
      {user?.role === 'admin' && <select aria-label="Assigned team" value={filters.team} onChange={(event) => setFilters({ ...filters, team: event.target.value })}><option value="">All teams</option>{teams.map((team) => <option key={team.id} value={team.name}>{team.name}</option>)}</select>}
      <button className="primary-button" type="submit">Apply filters</button>
    </form>
    <section className="panel resource-panel">
      {loading ? <div className="resource-message">Loading leads…</div> : error ? <div className="resource-message resource-error" role="alert">{error}</div> : !data?.results?.length ? <div className="resource-message">No leads match these filters.</div> : <div className="table-scroll"><table className="resource-table leads-table"><thead><tr><th>Lead</th><th>Company</th><th>Score</th><th>Lifecycle</th><th>Priority</th><th>Team</th><th>Country</th></tr></thead><tbody>{data.results.map((lead) => <tr key={lead.lead_id}><td><Link className="lead-primary" to={`/leads/${encodeURIComponent(lead.lead_id)}`}><strong>{[lead.first_name, lead.last_name].filter(Boolean).join(' ') || lead.lead_id}</strong><small>{lead.email || lead.lead_id}</small></Link></td><td>{lead.company || '—'}</td><td><span className="score-pill">{lead.lead_score}</span></td><td>{lead.lifecycle_stage}</td><td><span className={`priority-tag priority-tag--${lead.priority?.toLowerCase()}`}>{lead.priority}</span></td><td>{lead.assigned_team}</td><td>{lead.country || '—'}</td></tr>)}</tbody></table></div>}
      {!loading && !error && data && <div className="pagination-row"><span>{data.count.toLocaleString()} lead(s) · Page {page} of {Math.max(pages, 1)}</span><div><button className="secondary-button" disabled={page <= 1} onClick={() => changePage(page - 1)}>Previous</button><button className="secondary-button" disabled={page >= pages} onClick={() => changePage(page + 1)}>Next</button></div></div>}
    </section>
    <p className="resource-footnote">Lead records are sourced from the ETL warehouse and are read-only here to preserve source-system and ETL ownership.</p>
  </section>
}
