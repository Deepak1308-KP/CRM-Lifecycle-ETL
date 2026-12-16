import { useEffect, useState } from 'react'
import { apiRequest } from '../auth/api'

const blank = { email: '', full_name: '', role: 'team_user', team_id: '', password: '' }

export default function UserManagement() {
  const [users, setUsers] = useState([])
  const [teams, setTeams] = useState([])
  const [form, setForm] = useState(blank)
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  async function load() {
    setError('')
    try {
      const [userData, teamData] = await Promise.all([apiRequest('/users/'), apiRequest('/teams/')])
      setUsers(userData.results || userData)
      setTeams(teamData)
    } catch (cause) { setError(cause.message) }
  }
  useEffect(() => {
    let active = true
    Promise.all([apiRequest('/users/'), apiRequest('/teams/')]).then(([userData, teamData]) => {
      if (!active) return
      setUsers(userData.results || userData)
      setTeams(teamData)
    }).catch((cause) => { if (active) setError(cause.message) })
    return () => { active = false }
  }, [])

  function startEdit(user) {
    setEditing(user.id)
    setForm({ email: user.email, full_name: user.full_name, role: user.role, team_id: user.team_id || '', password: '' })
    setNotice('')
  }
  function reset() { setEditing(null); setForm(blank) }

  async function submit(event) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('')
    const payload = { ...form, team_id: form.role === 'admin' ? null : Number(form.team_id) }
    if (!payload.password) delete payload.password
    try {
      await apiRequest(editing ? `/users/${editing}/` : '/users/', {
        method: editing ? 'PATCH' : 'POST', body: JSON.stringify(payload),
      })
      setNotice(editing ? 'User access updated.' : 'User created.')
      reset(); await load()
    } catch (cause) {
      const details = cause.data && typeof cause.data === 'object' ? Object.entries(cause.data).map(([field, messages]) => `${field}: ${Array.isArray(messages) ? messages.join(' ') : messages}`).join(' · ') : ''
      setError(details || cause.message)
    } finally { setBusy(false) }
  }

  return <section className="resource-page">
    <div className="resource-heading"><div><span className="eyebrow"><i className="live-dot" /> ADMINISTRATION</span><h2>User Management</h2><p>Create accounts and assign team-based access.</p></div></div>
    <div className="user-management-grid">
      <section className="panel user-form-panel"><h3>{editing ? 'Edit user access' : 'Add a team user'}</h3><p>Role and team permissions are validated by the server.</p>
        <form className="user-form" onSubmit={submit}>
          <label>Email<input required type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
          <label>Full name<input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></label>
          <label>Role<select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value, team_id: e.target.value === 'admin' ? '' : form.team_id })}><option value="team_user">Team User</option><option value="admin">Admin</option></select></label>
          {form.role === 'team_user' && <label>Team<select required value={form.team_id} onChange={(e) => setForm({ ...form, team_id: e.target.value })}><option value="">Choose a team</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label>}
          {!editing && <label>Temporary password<input required minLength="12" type="password" autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>}
          {error && <div className="login-error" role="alert">{error}</div>}{notice && <div className="user-notice" role="status">{notice}</div>}
          <div className="user-form-actions"><button className="login-submit" disabled={busy}>{busy ? 'Saving…' : editing ? 'Save access' : 'Create user'}</button>{editing && <button type="button" className="secondary-button" onClick={reset}>Cancel</button>}</div>
        </form>
      </section>
      <section className="panel user-list-panel"><div className="panel-header"><div><h2>Workspace users</h2><p>Accounts and current access assignments</p></div><button className="secondary-button" onClick={load}>Refresh</button></div>
        <div className="table-scroll"><table className="resource-table"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Team</th><th>Status</th><th /></tr></thead><tbody>{users.map((user) => <tr key={user.id}><td>{user.full_name}</td><td>{user.email}</td><td>{user.role === 'admin' ? 'Admin' : 'Team User'}</td><td>{user.team_name || '—'}</td><td>{user.is_active ? 'Active' : 'Inactive'}</td><td><button className="text-link" onClick={() => startEdit(user)}>Edit</button></td></tr>)}</tbody></table></div>
      </section>
    </div>
  </section>
}
