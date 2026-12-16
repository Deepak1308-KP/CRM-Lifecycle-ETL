import { useEffect, useState } from 'react'
import { useAuth } from '../auth/useAuth'

function localGreeting(date) {
  const hour = date.getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  if (hour < 21) return 'Good evening'
  return 'Good night'
}

function greetingName(user) {
  const displayName = user?.preferences?.display_name?.trim()
  if (displayName) return displayName
  if (user?.role === 'admin') return 'Admin'
  return user?.team?.name?.replace(/\s*\(Onboarding\)$/i, '') || user?.name || 'Team'
}

export default function LifecycleGreeting() {
  const { user } = useAuth()
  const [greeting, setGreeting] = useState(() => localGreeting(new Date()))

  useEffect(() => {
    let timer
    const update = () => {
      const now = new Date()
      setGreeting(localGreeting(now))
      timer = window.setTimeout(update, 60_000 - now.getSeconds() * 1_000 - now.getMilliseconds())
    }
    const onVisible = () => { if (document.visibilityState === 'visible') { window.clearTimeout(timer); update() } }
    update()
    document.addEventListener('visibilitychange', onVisible)
    return () => { window.clearTimeout(timer); document.removeEventListener('visibilitychange', onVisible) }
  }, [])

  return <div className="lifecycle-greeting">
    <div className="eyebrow"><span className="live-dot" /> YOUR LIFECYCLE AT A GLANCE</div>
    <h2>{greeting}, {greetingName(user)} <span className="wave">✦</span></h2>
    <p>Here's what's happening across your customer lifecycle today.</p>
  </div>
}
