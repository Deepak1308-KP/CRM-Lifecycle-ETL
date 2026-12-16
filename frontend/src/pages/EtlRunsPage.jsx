import { useEffect, useState } from 'react'
import { Play, RefreshCw } from 'lucide-react'
import { apiRequest } from '../auth/api'

export default function EtlRunsPage() {
  const [data, setData] = useState(null)
  const [statusFilter, setStatusFilter] = useState('')
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [triggering, setTriggering] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [logLines, setLogLines] = useState(null)
  const [logsError, setLogsError] = useState('')
  async function load(nextPage = page) {
    setLoading(true); setError('')
    const params = new URLSearchParams({ page: String(nextPage), page_size: '20' })
    if (statusFilter) params.set('status', statusFilter)
    try { setData(await apiRequest(`/etl-runs/?${params}`)) } catch (cause) { setError(cause.message) } finally { setLoading(false) }
  }
  useEffect(() => {
    let active = true
    const params = new URLSearchParams({ page: '1', page_size: '20' })
    if (statusFilter) params.set('status', statusFilter)
    apiRequest(`/etl-runs/?${params}`).then((result) => { if (active) setData(result) })
      .catch((cause) => { if (active) setError(cause.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [statusFilter])
  async function runPipeline() {
    setTriggering(true); setError(''); setNotice('ETL run started. This request waits for the pipeline and its database lock.')
    try {
      const result = await apiRequest('/etl-runs/trigger/', { method: 'POST', body: JSON.stringify({}) })
      setNotice(`Run ${result.run_id} completed successfully in ${result.duration_seconds}s.`)
      setPage(1); await load(1)
    } catch (cause) {
      setNotice('')
      setError(cause.data?.detail || cause.message)
      await load(1)
    } finally { setTriggering(false) }
  }
  async function showLogs() {
    setLogsError('')
    try { const result = await apiRequest('/etl-runs/logs/'); setLogLines(result.lines) } catch (cause) { setLogsError(cause.message) }
  }
  function goPage(next) { setPage(next); load(next) }

  return <section className="resource-page">
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> PIPELINE OPERATIONS</span><h2>ETL Runs</h2><p>Execution history and logs from the existing CRM lifecycle pipeline.</p></div><div className="run-actions"><button className="secondary-button" onClick={showLogs}><RefreshCw size={14} /> View logs</button><button className="primary-button" onClick={runPipeline} disabled={triggering}><Play size={14} />{triggering ? 'Running pipeline…' : 'Run ETL now'}</button></div></div>
    {notice && <div className="user-notice" role="status">{notice}</div>}{error && <div className="login-error" role="alert">{error}</div>}
    {(logLines || logsError) && <section className="panel log-panel"><div className="panel-header"><div><h2>Recent pipeline log</h2><p>Last 300 sanitized lines from logs/pipeline.log</p></div><button className="text-link" onClick={() => setLogLines(null)}>Close</button></div>{logsError ? <p className="resource-error">{logsError}</p> : <pre>{logLines.join('\n') || 'The log file is empty.'}</pre>}</section>}
    <div className="filter-bar"><label>Status <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1); setLoading(true); setError('') }}><option value="">All statuses</option><option value="SUCCESS">Success</option><option value="FAILED">Failed</option><option value="STARTED">Started</option></select></label><button className="secondary-button" onClick={() => load(page)} disabled={loading}><RefreshCw size={14} /> Refresh</button></div>
    <section className="panel resource-panel">
      {loading ? <div className="resource-message">Loading ETL history…</div> : error && !data ? <div className="resource-message resource-error" role="alert">{error}</div> : !data?.results?.length ? <div className="resource-message">No ETL runs have been recorded.</div> : <div className="table-scroll"><table className="resource-table"><thead><tr><th>Run ID</th><th>Started</th><th>Business date</th><th>Status</th><th>Duration</th><th>Inputs</th><th>Loaded</th><th>Rejected</th><th>Error</th></tr></thead><tbody>{data.results.map((run) => <tr key={run.run_id}><td className="run-id">{run.run_id}</td><td>{run.started_at ? new Date(run.started_at).toLocaleString() : '—'}</td><td>{run.business_as_of_date}</td><td><span className={`status-pill status-pill--${run.run_status?.toLowerCase()}`}>{run.run_status}</span></td><td>{run.duration_seconds == null ? '—' : `${run.duration_seconds}s`}</td><td><details><summary>Counts</summary><pre>{JSON.stringify(run.source_row_counts, null, 2)}</pre></details></td><td><details><summary>Counts</summary><pre>{JSON.stringify(run.loaded_row_counts, null, 2)}</pre></details></td><td><details><summary>Counts</summary><pre>{JSON.stringify(run.rejected_row_counts, null, 2)}</pre></details></td><td>{run.error_details || '—'}</td></tr>)}</tbody></table></div>}
      {data && <div className="pagination-row"><span>{data.count} run(s) · Page {page} of {Math.max(data.total_pages, 1)}</span><div><button className="secondary-button" disabled={page <= 1} onClick={() => goPage(page - 1)}>Previous</button><button className="secondary-button" disabled={page >= data.total_pages} onClick={() => goPage(page + 1)}>Next</button></div></div>}
    </section>
    <p className="resource-footnote">Runs use the existing ETL pipeline and share a MySQL advisory lock with CLI invocations. Trigger access is Admin-only.</p>
  </section>
}
