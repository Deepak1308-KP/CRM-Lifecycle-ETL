import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'
import { apiRequest } from '../auth/api'

export default function DataQualityPage() {
  const [payload, setPayload] = useState(null)
  const [sources, setSources] = useState([])
  const [reasons, setReasons] = useState([])
  const [filters, setFilters] = useState({ source: '', reason: '' })
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  async function load(nextPage = page) {
    setLoading(true); setError('')
    const params = new URLSearchParams({ page: String(nextPage), page_size: '50' })
    if (filters.source) params.set('source', filters.source)
    if (filters.reason) params.set('reason', filters.reason)
    try {
      const result = await apiRequest(`/data-quality/?${params}`)
      setPayload(result); setSources(result.sources || []); setReasons(result.reasons || [])
    } catch (cause) { setError(cause.message) } finally { setLoading(false) }
  }
  useEffect(() => {
    let active = true
    const params = new URLSearchParams({ page: '1', page_size: '50' })
    if (filters.source) params.set('source', filters.source)
    if (filters.reason) params.set('reason', filters.reason)
    apiRequest(`/data-quality/?${params}`).then((result) => {
      if (!active) return
      setPayload(result); setSources(result.sources || []); setReasons(result.reasons || [])
    }).catch((cause) => { if (active) setError(cause.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [filters.source, filters.reason])
  function changeFilter(field, value) {
    setFilters((current) => ({ ...current, [field]: value })); setPage(1); setLoading(true); setError('')
  }
  return <section className="resource-page">
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> WAREHOUSE QUALITY</span><h2>Data Quality</h2><p>Cleaning rejects and orphan child records from the latest successful ETL run.</p></div><span className="snapshot-badge">{payload?.snapshot?.business_as_of_date || 'No snapshot'}</span></div>
    <div className="quality-summary"><article className="panel"><span>Records matching filter</span><strong>{loading ? '—' : payload?.count ?? 0}</strong></article><article className="panel"><span>Available source files</span><strong>{sources.length}</strong></article><article className="panel"><span>Distinct rejection reasons</span><strong>{reasons.length}</strong></article></div>
    <div className="filter-bar"><label>Source<select value={filters.source} onChange={(event) => changeFilter('source', event.target.value)}><option value="">All sources</option>{sources.map((source) => <option key={source}>{source}</option>)}</select></label><label>Reason<select value={filters.reason} onChange={(event) => changeFilter('reason', event.target.value)}><option value="">All reasons</option>{reasons.map((reason) => <option key={reason}>{reason}</option>)}</select></label><span className="filter-hint"><Search size={14} /> Filters apply to the selected snapshot</span></div>
    <section className="panel resource-panel">{loading ? <div className="resource-message">Loading quality records…</div> : error ? <div className="resource-message resource-error" role="alert">{error}</div> : !payload?.results?.length ? <div className="resource-message">No reject or quarantine records match these filters.</div> : <div className="table-scroll"><table className="resource-table"><thead><tr><th>Source</th><th>Record ID</th><th>Field</th><th>Original value</th><th>Reason</th></tr></thead><tbody>{payload.results.map((row, index) => <tr key={`${row.source_file}-${row.source_record_id}-${row.field_name}-${index}`}><td>{row.source_file}</td><td>{row.source_record_id}</td><td>{row.field_name}</td><td>{row.original_value || '—'}</td><td>{row.rejection_reason}</td></tr>)}</tbody></table></div>}
      {payload && <div className="pagination-row"><span>{payload.count} record(s) · Page {page} of {Math.max(payload.total_pages, 1)}</span><div><button className="secondary-button" disabled={page <= 1} onClick={() => { const next = page - 1; setPage(next); load(next) }}>Previous</button><button className="secondary-button" disabled={page >= payload.total_pages} onClick={() => { const next = page + 1; setPage(next); load(next) }}>Next</button></div></div>}
    </section>
  </section>
}
