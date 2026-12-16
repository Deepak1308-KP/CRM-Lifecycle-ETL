import { Activity, ArrowUpRight, BadgeCheck, ShieldAlert } from 'lucide-react'
import { Link } from 'react-router-dom'

const activityIcons = {
  run: BadgeCheck,
  failed: ShieldAlert,
}

export default function RecentActivity({ items }) {
  return (
    <section className="panel activity-panel">
      <div className="panel-header">
        <div><h2>Recent pipeline activity</h2><p>Events recorded in ETL run history</p></div>
      </div>
      <div className="activity-list">
        {items.map((item) => {
          const Icon = activityIcons[item.type] ?? Activity
          return (
            <div className="activity-item" key={item.id}>
              <div className={`activity-icon activity-icon--${item.type}`}><Icon size={16} /></div>
              <div className="activity-copy"><strong>{item.title}</strong><span>{item.detail}</span></div>
              <time>{item.time ? new Date(item.time).toLocaleString() : '—'}</time>
            </div>
          )
        })}
      </div>
      {items.length === 0 && <p className="muted-cell">No ETL activity has been recorded.</p>}
      <Link className="activity-link" to="/etl-runs">View run history <ArrowUpRight size={14} /></Link>
    </section>
  )
}
