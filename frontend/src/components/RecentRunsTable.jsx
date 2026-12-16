import { ArrowUpRight, CheckCircle2, CircleAlert, Clock3 } from 'lucide-react'
import { Link } from 'react-router-dom'

export default function RecentRunsTable({ runs }) {
  const recordCount = (counts) => counts && Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0)
  return (
    <section className="panel runs-panel">
      <div className="panel-header">
        <div><h2>Recent ETL runs</h2><p>Latest pipeline activity and status</p></div>
        <Link className="text-link" to="/etl-runs">View all <ArrowUpRight size={14} /></Link>
      </div>
      <div className="table-scroll">
        <table className="runs-table">
          <thead><tr><th>Run ID</th><th>Started</th><th>Business date</th><th>Records</th><th>Duration</th><th>Status</th></tr></thead>
          <tbody>
            {runs.length === 0 && <tr><td colSpan="6" className="muted-cell">No ETL runs are recorded.</td></tr>}
            {runs.map((run) => (
              <tr key={run.run_id}>
                <td><span className="run-id">{run.run_id}</span></td>
                <td className="muted-cell">{run.started_at ? new Date(run.started_at).toLocaleString() : '—'}</td>
                <td>{run.business_as_of_date || '—'}</td>
                <td>{recordCount(run.source_row_counts)?.toLocaleString() ?? '—'}</td>
                <td><span className="duration-cell"><Clock3 size={13} />{run.duration_seconds == null ? 'Running' : `${run.duration_seconds}s`}</span></td>
                <td><span className={`status-pill status-pill--${run.run_status?.toLowerCase()}`}>
                  {run.run_status === 'SUCCESS' ? <CheckCircle2 size={13} /> : <CircleAlert size={13} />}{run.run_status}
                </span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="runs-table-footer"><span>Latest {runs.length} recorded run(s)</span><Link to="/etl-runs">Run history <ArrowUpRight size={13} /></Link></div>
    </section>
  )
}
