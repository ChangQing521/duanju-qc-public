import { http } from './client'

export async function fetchScriptProjects() { const { data } = await http.get('/api/scripts'); return data.projects || [] }
export async function fetchScriptEpisodes(projectId) { const { data } = await http.get(`/api/scripts/${projectId}/episodes`); return data }
export async function fetchScriptEpisode(episodeId) { const { data } = await http.get(`/api/scripts/episodes/${episodeId}`); return data }
export async function fetchPendingScripts() { const { data } = await http.get('/api/scripts/pending'); return data }
export async function approveScriptProject(projectId) { const { data } = await http.post(`/api/scripts/${projectId}/review`); return data }
export async function rejectScriptProject(projectId) { const { data } = await http.post(`/api/scripts/${projectId}/reject`); return data }
export async function deleteScriptProject(projectId) { const { data } = await http.delete(`/api/scripts/${projectId}`); return data }
export async function updateScriptDisplayMode(projectId, displayMode) { const { data } = await http.put(`/api/scripts/${projectId}/display-mode`, { display_mode: displayMode }); return data }
export async function updateScriptCharacterGenders(projectId, characterGenders) { const { data } = await http.put(`/api/scripts/${projectId}/character-genders`, { character_genders: characterGenders }); return data }
