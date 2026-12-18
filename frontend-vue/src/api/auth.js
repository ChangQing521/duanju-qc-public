import { clearSession, http, onSessionCleared, setSession } from './client.js'

const HEARTBEAT_INTERVAL_MS = 30_000
let heartbeatTimer = null

export async function login(username, password) {
  const { data } = await http.post('/api/auth/login', { username, password })
  if (!data.token) throw new Error('服务器返回无效响应')
  setSession(data.token, data.user)
  startSessionHeartbeat()
  return data
}

export async function fetchMe() {
  const { data } = await http.get('/api/auth/me')
  return data.user
}

export async function logout() {
  stopSessionHeartbeat()
  try { await http.post('/api/auth/logout') } catch {}
  clearSession()
}

export async function changePassword(oldPassword, newPassword) {
  const { data } = await http.post('/api/auth/change-password', { old_password: oldPassword, new_password: newPassword })
  return data
}

export function getStoredUser() {
  try { return JSON.parse(localStorage.getItem('qc_user')) } catch { return null }
}

export function isLoggedIn() { return !!localStorage.getItem('qc_token') }

export function stopSessionHeartbeat() {
  if (heartbeatTimer !== null) window.clearInterval(heartbeatTimer)
  heartbeatTimer = null
}

export function startSessionHeartbeat() {
  stopSessionHeartbeat()
  if (!isLoggedIn()) return
  const sendHeartbeat = () => {
    if (!isLoggedIn()) { stopSessionHeartbeat(); return }
    http.post('/api/auth/heartbeat').catch(() => {})
  }
  sendHeartbeat()
  heartbeatTimer = window.setInterval(sendHeartbeat, HEARTBEAT_INTERVAL_MS)
}

onSessionCleared(stopSessionHeartbeat)
