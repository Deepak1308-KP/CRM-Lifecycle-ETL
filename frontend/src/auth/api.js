const ACCESS_KEY = 'crm-access-token'
const REFRESH_KEY = 'crm-refresh-token'

export const tokenStore = {
  get access() { return window.sessionStorage.getItem(ACCESS_KEY) },
  get refresh() { return window.sessionStorage.getItem(REFRESH_KEY) },
  save({ access, refresh }) {
    if (access) window.sessionStorage.setItem(ACCESS_KEY, access)
    if (refresh) window.sessionStorage.setItem(REFRESH_KEY, refresh)
  },
  clear() {
    window.sessionStorage.removeItem(ACCESS_KEY)
    window.sessionStorage.removeItem(REFRESH_KEY)
  },
}

async function readResponse(response) {
  const data = response.status === 204 || response.status === 205 ? null : await response.json().catch(() => null)
  if (!response.ok) {
    const error = new Error(data?.detail || data?.error || 'The request could not be completed.')
    error.status = response.status
    error.data = data
    throw error
  }
  return data
}

export async function apiRequest(path, options = {}, retry = true) {
  const headers = new Headers(options.headers || {})
  if (tokenStore.access) headers.set('Authorization', `Bearer ${tokenStore.access}`)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  let response = await fetch(`/api${path}`, { ...options, headers })
  if (response.status === 401 && retry && tokenStore.refresh && path !== '/auth/token/refresh/') {
    const refreshed = await fetch('/api/auth/token/refresh/', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh: tokenStore.refresh }),
    })
    if (refreshed.ok) {
      const tokens = await refreshed.json()
      tokenStore.save(tokens)
      return apiRequest(path, options, false)
    }
    tokenStore.clear()
    window.dispatchEvent(new Event('crm-auth-expired'))
  }
  return readResponse(response)
}

export async function loginRequest(email, password) {
  const response = await fetch('/api/auth/token/', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  const tokens = await readResponse(response)
  tokenStore.save(tokens)
  return apiRequest('/auth/me/')
}

export async function logoutRequest() {
  try {
    if (tokenStore.refresh) await apiRequest('/auth/logout/', { method: 'POST', body: JSON.stringify({ refresh: tokenStore.refresh }) }, false)
  } finally {
    tokenStore.clear()
  }
}
