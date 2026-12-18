import axios from 'axios'

export const http = axios.create({ baseURL: '' })
let redirectingToLogin = false
const sessionClearedListeners = new Set()

export function onSessionCleared(listener) {
  sessionClearedListeners.add(listener)
  return () => sessionClearedListeners.delete(listener)
}

export function setSession(token, user) {
  redirectingToLogin = false
  localStorage.setItem('qc_token', token)
  localStorage.setItem('qc_user', JSON.stringify(user))
}

function clearSession() {
  localStorage.removeItem('qc_token')
  localStorage.removeItem('qc_user')
  for (const listener of sessionClearedListeners) {
    try { listener() } catch (error) { console.error('Failed to clear session state:', error) }
  }
}

function redirectToLogin() {
  clearSession()
  if (redirectingToLogin || window.location.pathname === '/login') return
  redirectingToLogin = true
  window.location.href = '/login'
}

export function isAuthenticationError(error) {
  return error?.response?.status === 401 || error?.status === 401 || error?.code === 'QC_AUTH_REQUIRED'
}

function isLoginRequest(url) {
  return String(url || '').split('?')[0].endsWith('/api/auth/login')
}

function authenticationError() {
  const error = new Error('登录已过期，请重新登录。')
  error.code = 'QC_AUTH_REQUIRED'
  error.response = { status: 401, data: { detail: error.message } }
  return error
}

export function errorMessage(error, fallback = '请求失败') {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail)) return detail.map(item => item?.msg || item?.message).filter(Boolean).join('；') || fallback
  if (typeof error?.message === 'string' && error.message.trim()) return error.message
  return fallback
}

http.interceptors.request.use((config) => {
  const token = localStorage.getItem('qc_token')
  config._qcSessionToken = token || ''
  if (!token && /^\/api\/qc\/(?:jobs|batches)(?:\/|$)/.test(config.url || '')) {
    redirectToLogin()
    return Promise.reject(authenticationError())
  }
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error) => {
    if (isAuthenticationError(error) && !isLoginRequest(error.config?.url)
      && error.config?._qcSessionToken === (localStorage.getItem('qc_token') || '')) {
      redirectToLogin()
    }
    error.userMessage = errorMessage(error)
    return Promise.reject(error)
  },
)

export async function authFetch(url, options = {}) {
  const token = localStorage.getItem('qc_token')
  if (token) {
    options.headers = { ...(options.headers || {}), Authorization: `Bearer ${token}` }
  }
  const response = await fetch(url, options)
  if (response.status === 401 && !isLoginRequest(url)
    && (token || '') === (localStorage.getItem('qc_token') || '')) {
    redirectToLogin()
  }
  if (!response.ok) {
    let detail = ''
    try { detail = (await response.json())?.detail || '' } catch {}
    const error = new Error(typeof detail === 'string' ? detail : '请求失败')
    error.response = { status: response.status, data: { detail } }
    if (response.status === 401) error.code = 'QC_AUTH_REQUIRED'
    throw error
  }
  return response
}

export { clearSession }
