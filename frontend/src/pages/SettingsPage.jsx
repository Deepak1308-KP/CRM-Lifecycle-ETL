import { useState } from 'react'
import { Bell, Check, KeyRound, MonitorCog, UserRound } from 'lucide-react'
import { apiRequest } from '../auth/api'
import { useAuth } from '../auth/useAuth'

const defaultPreferences = { theme: 'light', notify_etl: true, notify_quality: true, notify_queue: true, display_name: '' }

function errorMessage(error) {
  const data = error?.data
  if (data && typeof data === 'object') {
    const first = Object.values(data).flat()[0]
    if (typeof first === 'string') return first
  }
  return error?.message || 'The change could not be saved.'
}

export default function SettingsPage() {
  const { user, updateUser } = useAuth()
  const [displayName, setDisplayName] = useState(user?.preferences?.display_name || user?.name || '')
  const [preferences, setPreferences] = useState({ ...defaultPreferences, ...(user?.preferences || {}) })
  const [profileStatus, setProfileStatus] = useState('')
  const [profileError, setProfileError] = useState('')
  const [passwords, setPasswords] = useState({ current_password: '', new_password: '', confirm: '' })
  const [passwordStatus, setPasswordStatus] = useState('')
  const [passwordError, setPasswordError] = useState('')
  const [savingProfile, setSavingProfile] = useState(false)
  const [savingPassword, setSavingPassword] = useState(false)

  const saveProfile = async (event) => {
    event.preventDefault()
    setSavingProfile(true); setProfileStatus(''); setProfileError('')
    try {
      const profile = await apiRequest('/auth/settings/', { method: 'PATCH', body: JSON.stringify({
        full_name: displayName.trim(), display_name: displayName.trim(), theme: preferences.theme,
        notify_etl: preferences.notify_etl, notify_quality: preferences.notify_quality, notify_queue: preferences.notify_queue,
      }) })
      updateUser(profile)
      setProfileStatus('Your profile and preferences have been saved.')
    } catch (error) { setProfileError(errorMessage(error)) }
    finally { setSavingProfile(false) }
  }

  const savePassword = async (event) => {
    event.preventDefault()
    setPasswordStatus(''); setPasswordError('')
    if (passwords.new_password !== passwords.confirm) { setPasswordError('The new passwords do not match.'); return }
    setSavingPassword(true)
    try {
      const result = await apiRequest('/auth/change-password/', { method: 'POST', body: JSON.stringify({ current_password: passwords.current_password, new_password: passwords.new_password }) })
      setPasswordStatus(result.detail || 'Password changed successfully.')
      setPasswords({ current_password: '', new_password: '', confirm: '' })
    } catch (error) { setPasswordError(errorMessage(error)) }
    finally { setSavingPassword(false) }
  }

  const changePreference = (key, value) => setPreferences((current) => ({ ...current, [key]: value }))

  return <div className="settings-page">
    <section className="page-intro">
      <div className="eyebrow"><span className="live-dot" /> ACCOUNT PREFERENCES</div>
      <h2>Settings</h2>
      <p>Manage your profile, sign-in security, appearance, and notification preferences.</p>
    </section>

    <div className="settings-grid">
      <section className="panel settings-card">
        <header className="settings-card-head"><span className="settings-icon"><UserRound size={18} /></span><div><h3>Profile</h3><p>Update how your name appears in the CRM.</p></div></header>
        <div className="settings-fields">
          <label>Display name<input value={displayName} maxLength={100} onChange={(event) => setDisplayName(event.target.value)} required /></label>
          <label>Email address<input value={user?.email || ''} readOnly disabled /></label>
          <div className="settings-readonly-grid">
            <label>Account role<input value={user?.role === 'admin' ? 'Admin' : 'Team User'} readOnly disabled /></label>
            <label>Assigned team<input value={user?.team?.name || (user?.role === 'admin' ? 'All teams' : 'Unassigned')} readOnly disabled /></label>
          </div>
          <p className="settings-help">Role and team assignment are managed by an administrator and cannot be changed here.</p>
        </div>
      </section>

      <section className="panel settings-card">
        <header className="settings-card-head"><span className="settings-icon"><MonitorCog size={18} /></span><div><h3>Appearance</h3><p>Your theme is saved to your account.</p></div></header>
        <div className="theme-choice-row">
          {['light', 'dark'].map((value) => <label key={value} className={`theme-choice ${preferences.theme === value ? 'theme-choice--selected' : ''}`}>
            <input type="radio" name="theme" value={value} checked={preferences.theme === value} onChange={() => changePreference('theme', value)} />
            <span className={`theme-preview theme-preview--${value}`}><i /><i /><i /></span><span><strong>{value === 'light' ? 'Light' : 'Dark'}</strong><small>{value === 'light' ? 'Bright workspace' : 'Low-light workspace'}</small></span>
          </label>)}
        </div>
      </section>

      <section className="panel settings-card">
        <header className="settings-card-head"><span className="settings-icon"><Bell size={18} /></span><div><h3>Notifications</h3><p>Choose which real CRM events can notify you.</p></div></header>
        <div className="preference-list">
          <label><span><strong>ETL run updates</strong><small>Successful and failed pipeline runs</small></span><input type="checkbox" checked={preferences.notify_etl} onChange={(event) => changePreference('notify_etl', event.target.checked)} /></label>
          <label><span><strong>Data quality alerts</strong><small>Rejected or quarantined data recorded by a run</small></span><input type="checkbox" checked={preferences.notify_quality} onChange={(event) => changePreference('notify_quality', event.target.checked)} /></label>
          <label><span><strong>Team queue updates</strong><small>Changes in actionable lead counts</small></span><input type="checkbox" checked={preferences.notify_queue} onChange={(event) => changePreference('notify_queue', event.target.checked)} /></label>
        </div>
      </section>

      <section className="panel settings-card">
        <header className="settings-card-head"><span className="settings-icon"><KeyRound size={18} /></span><div><h3>Change password</h3><p>Confirm your current password to set a new one.</p></div></header>
        <form className="settings-fields" onSubmit={savePassword}>
          <label>Current password<input type="password" autoComplete="current-password" value={passwords.current_password} onChange={(event) => setPasswords({ ...passwords, current_password: event.target.value })} /></label>
          <label>New password<input type="password" autoComplete="new-password" value={passwords.new_password} onChange={(event) => setPasswords({ ...passwords, new_password: event.target.value })} /></label>
          <label>Confirm new password<input type="password" autoComplete="new-password" value={passwords.confirm} onChange={(event) => setPasswords({ ...passwords, confirm: event.target.value })} /></label>
          {passwordError && <p className="settings-message settings-message--error" role="alert">{passwordError}</p>}
          {passwordStatus && <p className="settings-message settings-message--success" role="status"><Check size={14} />{passwordStatus}</p>}
          <button type="submit" className="secondary-button settings-password-button" disabled={savingPassword || !passwords.current_password || !passwords.new_password || !passwords.confirm}>{savingPassword ? 'Updating…' : 'Update password'}</button>
        </form>
      </section>

      <div className="settings-save-row">
        {profileError && <p className="settings-message settings-message--error" role="alert">{profileError}</p>}
        {profileStatus && <p className="settings-message settings-message--success" role="status"><Check size={14} />{profileStatus}</p>}
        <button type="button" className="primary-button" disabled={savingProfile} onClick={saveProfile}>{savingProfile ? 'Saving…' : 'Save preferences'}</button>
      </div>
    </div>
  </div>
}
