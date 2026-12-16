import { ArrowUpRight, AlertTriangle, ShieldCheck, Target, UsersRound } from 'lucide-react'

const icons = { users: UsersRound, target: Target, shield: ShieldCheck, alert: AlertTriangle }

export default function MetricCard({ metric }) {
  const Icon = icons[metric.icon]
  return (
    <article className="metric-card">
      <div className={`metric-icon metric-icon--${metric.tone}`}><Icon size={19} strokeWidth={1.8} /></div>
      <div className="metric-content">
        <p className="metric-label">{metric.label}</p>
        <div className="metric-value-row"><strong>{metric.value}</strong>{metric.change && <span className={`metric-change metric-change--${metric.tone}`}>{metric.change}</span>}</div>
        <p className="metric-caption">{metric.caption}</p>
      </div>
      <ArrowUpRight className="metric-arrow" size={16} />
    </article>
  )
}
