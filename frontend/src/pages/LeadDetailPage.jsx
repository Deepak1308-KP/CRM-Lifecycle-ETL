import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { apiRequest } from '../auth/api'

const sections = [
  ['activities', 'Activities', ['activity_id', 'activity_type', 'activity_date']],
  ['opportunities', 'Opportunities', ['opp_id', 'stage', 'amount', 'close_date']],
  ['orders', 'Orders', ['order_id', 'order_date', 'amount', 'contract_end_date']],
  ['tickets', 'Support tickets', ['ticket_id', 'opened_date', 'severity', 'status']],
]

function DetailTable({ rows, columns }) {
  if (!rows?.length) return <div className="empty-inline">No related records in the warehouse.</div>
  return <div className="table-scroll"><table className="resource-table"><thead><tr>{columns.map((column) => <th key={column}>{column.replaceAll('_', ' ')}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={row[columns[0]] || index}>{columns.map((column) => <td key={column}>{row[column] ?? '—'}</td>)}</tr>)}</tbody></table></div>
}

export default function LeadDetailPage() {
  const { leadId } = useParams()
  const [payload, setPayload] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    let active = true
    apiRequest(`/leads/${encodeURIComponent(leadId)}/`).then((data) => { if (active) setPayload(data) })
      .catch((cause) => { if (active) setError(cause.message) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [leadId])
  const lead = payload?.lead
  if (loading) return <div className="panel resource-message">Loading lead record…</div>
  if (error || !lead) return <section className="panel resource-message resource-error" role="alert">{error || 'Lead unavailable in your authorized scope.'}</section>

  return <section className="resource-page">
    <Link to="/leads" className="back-link"><ArrowLeft size={15} /> Back to leads</Link>
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> LEAD DETAIL · {lead.lead_id}</span><h2>{[lead.first_name, lead.last_name].filter(Boolean).join(' ') || lead.lead_id}</h2><p>{lead.company || 'Company not provided'} · {lead.email || 'No email'}</p></div><span className={`priority-tag priority-tag--${lead.priority?.toLowerCase()}`}>{lead.priority}</span></div>
    <section className="lead-summary-grid">
      {Object.entries({ Score: lead.lead_score, 'Score band': lead.score_band, Lifecycle: lead.lifecycle_stage, Team: lead.assigned_team, Status: lead.lead_status, Source: lead.source, Country: lead.country, Phone: lead.phone, Owner: lead.owner, 'Routing reason': lead.routing_reason, 'Score reason': lead.score_reason }).map(([label, value]) => <article className="panel lead-summary-item" key={label}><span>{label}</span><strong>{value || '—'}</strong></article>)}
    </section>
    {sections.map(([key, title, columns]) => <section className="panel detail-section" key={key}><div className="panel-header"><div><h2>{title}</h2><p>{lead[key]?.length || 0} related record(s), latest first</p></div></div><DetailTable rows={lead[key]} columns={columns} /></section>)}
    <p className="resource-footnote">Warehouse snapshot {payload.snapshot.business_as_of_date}. Updates are disabled because ETL owns these source records.</p>
  </section>
}
