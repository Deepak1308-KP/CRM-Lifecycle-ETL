import { useEffect, useMemo, useState } from 'react'
import { AuthContext } from './AuthContext.js'
import { apiRequest, loginRequest, logoutRequest, tokenStore } from './api'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(() => Boolean(tokenStore.access || tokenStore.refresh))

  useEffect(() => {
    let active = true
    const expireSession = () => { setUser(null); setLoading(false) }
    window.addEventListener('crm-auth-expired', expireSession)
    if (!tokenStore.access && !tokenStore.refresh) {
      return () => { active = false; window.removeEventListener('crm-auth-expired', expireSession) }
    }
    apiRequest('/auth/me/').then((profile) => {
      if (active) setUser(profile)
    }).catch(() => {
      tokenStore.clear()
      if (active) setUser(null)
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false; window.removeEventListener('crm-auth-expired', expireSession) }
  }, [])

  const value = useMemo(() => ({
    user,
    loading,
    async login(email, password) {
      const profile = await loginRequest(email, password)
      setUser(profile)
      return profile
    },
    updateUser(profile) { setUser(profile) },
    async refreshProfile() {
      const profile = await apiRequest('/auth/me/')
      setUser(profile)
      return profile
    },
    async logout() {
      try { await logoutRequest() } finally { setUser(null) }
    },
  }), [user, loading])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
