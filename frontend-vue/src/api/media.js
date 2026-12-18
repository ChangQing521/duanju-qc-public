import { http } from './client'

export async function fetchVoiceCloneStatus() { const { data } = await http.get('/api/voice-clone/status'); return data }
export async function fetchVoiceProfiles(projectId) { const { data } = await http.get('/api/voice-clone/profiles', { params: { project_id: projectId } }); return data.profiles || [] }
export async function createVoiceProfile(formData) { const { data } = await http.post('/api/voice-clone/profiles', formData); return data }
export async function updateVoiceProfile(profileId, payload) { const { data } = await http.put(`/api/voice-clone/profiles/${profileId}`, payload); return data.profile }
export async function deleteVoiceProfile(profileId) { await http.delete(`/api/voice-clone/profiles/${profileId}`) }
export async function createVoiceCloneJob(payload) { const { data } = await http.post('/api/voice-clone/generate', payload); return data }
