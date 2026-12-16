import { useState } from 'react'
import { Eye, EyeOff, LockKeyhole, Mail, ShieldCheck } from 'lucide-react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export default function Login() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [fieldErrors, setFieldErrors] = useState({})

  if (user) return <Navigate to={user.role === 'admin' ? '/' : '/queues'} replace />

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = {}
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) nextErrors.email = 'Enter a valid email address.'
    if (!password) nextErrors.password = 'Enter your password.'
    setFieldErrors(nextErrors)
    setError('')
    if (Object.keys(nextErrors).length) return
    setBusy(true)
    try {
      const profile = await login(email.trim(), password)
      const requested = location.state?.from?.pathname
      navigate(requested && requested !== '/login' ? requested : profile.role === 'admin' ? '/' : '/queues', { replace: true })
    } catch (cause) {
      setError(cause.status === 401 ? 'Email or password is incorrect.' : cause.message || 'Unable to sign in. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login-shell">
      <section className="login-brand-panel">
        <div className="login-brand"><span className="login-brand-mark">F</span><span><strong>Furnishka</strong><small>Lifecycle CRM</small></span></div>
        <div className="login-brand-message"><span className="login-overline">CUSTOMER OPERATIONS</span><h1>Every customer journey, clearly in view.</h1><p>Bring lifecycle signals, team ownership, and customer context into one secure workspace.</p></div>
        <div className="login-security"><ShieldCheck size={17} /><span>Secure access for your organization</span></div>
      </section>
      <section className="login-form-panel">
        <div className="login-card">
          <div className="login-card-icon"><LockKeyhole size={19} /></div>
          <span className="login-overline">WELCOME BACK</span>
          <h2>Sign in to your workspace</h2>
          <p className="login-description">Use your organization account to continue.</p>
          <form onSubmit={handleSubmit} noValidate>
            <label className="login-label" htmlFor="login-email">Email address</label>
            <div className={`login-input-wrap ${fieldErrors.email ? 'has-error' : ''}`}><Mail size={17} /><input id="login-email" type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@company.com" /></div>
            {fieldErrors.email && <span className="login-field-error">{fieldErrors.email}</span>}
            <label className="login-label login-password-label" htmlFor="login-password">Password</label>
            <div className={`login-input-wrap ${fieldErrors.password ? 'has-error' : ''}`}><LockKeyhole size={17} /><input id="login-password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Enter your password" /><button className="password-visibility" type="button" onClick={() => setShowPassword((current) => !current)} aria-label={showPassword ? 'Hide password' : 'Show password'}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div>
            {fieldErrors.password && <span className="login-field-error">{fieldErrors.password}</span>}
            {error && <div className="login-error" role="alert">{error}</div>}
            <button className="login-submit" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<span aria-hidden="true">→</span></button>
          </form>
          <div className="login-card-footer"><span>Access is managed by your CRM administrator.</span></div>
        </div>
      </section>
    </main>
  )
}
