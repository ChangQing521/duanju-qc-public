import { http } from './client'

export async function fetchDeepSeekSettings() { const { data } = await http.get('/api/settings/deepseek'); return data }
export async function saveDeepSeekSettings(payload) { const { data } = await http.put('/api/settings/deepseek', payload); return data }
export async function testDeepSeekConnection() { const { data } = await http.post('/api/settings/deepseek/test'); return data }
export async function fetchRewriteRules() { const { data } = await http.get('/api/settings/rewrite-rules'); return data.rules || [] }
export async function saveRewriteRules(rules) { const { data } = await http.put('/api/settings/rewrite-rules', { rules }); return data.rules || [] }
