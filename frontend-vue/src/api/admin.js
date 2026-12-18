import { http } from './client'

export async function adminCreateUser(username, password) { const { data } = await http.post('/api/admin/users', { username, password }); return data }
export async function fetchAdminSessions(params = {}) { const { data } = await http.get('/api/admin/sessions', { params }); return data }
export async function fetchUsers() { const { data } = await http.get('/api/admin/users'); return data.users || [] }
export async function deleteUser(username) { const { data } = await http.delete(`/api/admin/users/${encodeURIComponent(username)}`); return data }
export async function fetchAdminCacheSummary() { const { data } = await http.get('/api/admin/cache/summary'); return data }
export async function fetchAdminCacheFiles(root, params = {}) { const { data } = await http.get('/api/admin/cache/files', { params: { root, ...params } }); return data }
export async function fetchAdminCacheConfig() { const { data } = await http.get('/api/admin/cache/config'); return data }
export async function saveAdminCacheConfig(payload) { const { data } = await http.put('/api/admin/cache/config', payload); return data }
export async function cleanupAdminCache(payload = {}) { const { data } = await http.post('/api/admin/cache/cleanup', payload); return data }
export async function migrateAdminModelscopeCache() { const { data } = await http.post('/api/admin/cache/migrate-modelscope'); return data }
