import {
  Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null

  return (
    <div className="chart-tooltip">
      {label && <p className="chart-tooltip-title">{label}</p>}
      {payload.map((item) => (
        <div className="chart-tooltip-row" key={`${item.name}-${item.value}`}>
          <span className="chart-tooltip-dot" style={{ '--tooltip-color': item.color || item.payload?.color }} />
          <span>{item.name || item.payload?.name}</span>
          <strong>{item.value}</strong>
        </div>
      ))}
    </div>
  )
}

const chartColors = ['#176B63', '#C49A54', '#415A77', '#5B9B91', '#A9756B', '#547D91', '#91A0AE', '#B66E63', '#C6D1DC']

export function LifecycleChart({ data = [], total = 0, snapshotDate }) {
  const chartData = data.map((entry, index) => ({ ...entry, value: Number(entry.value || 0), color: entry.color || chartColors[index % chartColors.length] }))
  return (
    <section className="panel chart-panel">
      <div className="panel-header">
        <div><h2>Lifecycle distribution</h2><p>Lead assignment by current stage</p></div>
        <button className="select-button">This snapshot <span>⌄</span></button>
      </div>
      <div className="lifecycle-chart-body">
        <div className="donut-wrap">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie data={chartData} dataKey="value" nameKey="name" innerRadius={69} outerRadius={91} paddingAngle={2} stroke="none">
                {chartData.map((entry) => <Cell key={entry.name} fill={entry.color} />)}
              </Pie>
              <Tooltip content={<ChartTooltip />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="donut-center"><strong>{Number(total).toLocaleString()}</strong><span>Total leads</span></div>
        </div>
        <div className="chart-legend">
          {chartData.map((item) => (
            <div className="legend-row" key={item.name}>
              <span className="legend-dot" style={{ '--legend-color': item.color }} />
              <span className="legend-name">{item.name}</span>
              <strong>{item.value}</strong>
            </div>
          ))}
        </div>
      </div>
      <div className="panel-footnote"><span className="footnote-dot" /> Snapshot date: {snapshotDate || '—'}</div>
    </section>
  )
}

export function TeamWorkloadChart({ data = [], snapshotDate }) {
  return (
    <section className="panel chart-panel">
      <div className="panel-header">
        <div><h2>Team workload</h2><p>Actionable assignments by team</p></div>
        <button className="more-button" aria-label="More workload options">•••</button>
      </div>
      <div className="workload-legend"><span><i className="workload-key workload-key--actionable" />Actionable</span><span><i className="workload-key workload-key--suppressed" />Suppressed</span></div>
      <div className="workload-chart">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data.map((row) => ({ ...row, actionable: Number(row.actionable || 0), suppressed: Number(row.suppressed || 0) }))} layout="vertical" margin={{ top: 2, right: 18, bottom: 2, left: 3 }} barCategoryGap={8}>
            <CartesianGrid horizontal={false} stroke="var(--chart-grid)" />
            <XAxis type="number" axisLine={false} tickLine={false} tick={{ fill: 'var(--muted)', fontSize: 11 }} />
            <YAxis type="category" dataKey="team" width={92} axisLine={false} tickLine={false} tick={{ fill: 'var(--muted-strong)', fontSize: 11 }} />
            <Tooltip cursor={{ fill: 'var(--hover)' }} content={<ChartTooltip />} />
            <Bar dataKey="actionable" name="Actionable leads" stackId="work" fill="#176B63" radius={[0, 4, 4, 0]} />
            <Bar dataKey="suppressed" name="Suppressed leads" stackId="work" fill="#C49A54" radius={[0, 4, 4, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="panel-footnote"><span className="footnote-dot" /> Snapshot date: {snapshotDate || '—'}</div>
    </section>
  )
}
