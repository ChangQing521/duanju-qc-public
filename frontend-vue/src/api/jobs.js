import { http } from './client'

export async function fetchJobs() { const { data } = await http.get('/api/qc/jobs'); return data.jobs || [] }
export async function fetchJob(jobId, config = {}) { const { data } = await http.get(`/api/qc/jobs/${jobId}`, config); return data }
export async function createJobByUpload(formData) { const { data } = await http.post('/api/qc/jobs', formData); return data }
export async function cancelJob(jobId) { const { data } = await http.post(`/api/qc/jobs/${jobId}/cancel`); return data }
export async function retryJob(jobId) { const { data } = await http.post(`/api/qc/jobs/${jobId}/retry`); return data }
export async function confirmJob(jobId, confirmed) { const { data } = await http.post(`/api/qc/jobs/${jobId}/confirm`, { confirmed }); return data }
export async function deleteJob(jobId) { const { data } = await http.delete(`/api/qc/jobs/${jobId}`); return data }
export async function clearFinishedJobs() { const { data } = await http.delete('/api/qc/jobs'); return data }
export async function fetchJobVideo(jobId) { const { data } = await http.get(`/api/qc/jobs/${jobId}/video`, { responseType: 'blob' }); return data }
export async function downloadSelectedCorrectedSrt(jobIds) { const { data } = await http.post('/api/download-corrected-srt', { job_ids: jobIds }, { responseType: 'blob' }); return data }
function srtBatchForm(projectId, files) { const form = new FormData(); form.append('project_id', String(projectId)); files.forEach((file) => form.append('srt_files', file)); return form }
export async function previewSrtBatch(projectId, files) { const { data } = await http.post('/api/qc/batches/srt/preview', srtBatchForm(projectId, files)); return data }
export async function createSrtBatch(projectId, files) { const { data } = await http.post('/api/qc/batches/srt', srtBatchForm(projectId, files)); return data }
export async function fetchSrtBatch(batchId) { const { data } = await http.get(`/api/qc/batches/${batchId}`); return data }
export async function fetchServerStatus() { const { data } = await http.get('/api/status'); return data }
