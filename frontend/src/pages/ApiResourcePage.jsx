import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { apiRequest } from '../auth/api'

function displayValue(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  return String(value)
}

export default function ApiResourcePage({ title, description, endpoint, columns }) {
  const [payload, setPayload] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const load = () => {
    setLoading(true); setError('')
    apiRequest(endpoint).then(setPayload).catch((cause) => setError(cause.message)).finally(() => setLoading(false))
  }
  useEffect(() => {
    let active = true
    apiRequest(endpoint).then((data) => { if (active) setPayload(data) })
      .catch((cause) => { if (active) setError(cause.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [endpoint])
  const rows = payload?.results || []
  const fields = columns || (rows[0] ? Object.keys(rows[0]) : [])
  return <section className="resource-page">
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> SECURE CRM DATA</span><h2>{title}</h2><p>{description}</p></div><button className="secondary-button" onClick={load} disabled={loading}><RefreshCw size={14} /> Refresh</button></div>
    {payload?.snapshot && <div className="snapshot-note">Snapshot: {payload.snapshot.business_as_of_date} · Routing {payload.snapshot.routing_version} · Run {payload.snapshot.run_id}</div>}
    <section className="resource-panel panel">
      {loading ? <div className="resource-message">Loading data…</div> : error ? <div className="resource-message resource-error" role="alert">{error}</div> : rows.length === 0 ? <div className="resource-message">No records are available for this view.</div> : <div className="table-scroll"><table className="resource-table"><thead><tr>{fields.map((field) => <th key={field}>{field.replaceAll('_', ' ')}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={row.lead_id || row.run_id || row.id || index}>{fields.map((field) => <td key={field}>{displayValue(row[field])}</td>)}</tr>)}</tbody></table></div>}
      {!loading && !error && <div className="resource-count">{payload?.count ?? rows.length} records</div>}
    </section>
  </section>
}
