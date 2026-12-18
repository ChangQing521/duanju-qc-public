<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { createSrtBatch, errorMessage, fetchJob, fetchScriptProjects, fetchSrtBatch, previewSrtBatch } from '../api'
import { useJobsStore } from '../stores/jobs'
import { usePolling } from '../composables/usePolling'

const input = ref(null)
const files = ref([])
const projects = ref([])
const projectId = ref('')
const preview = ref(null)
const loading = ref(false)
const submitting = ref(false)
const jobsStore = useJobsStore()
const { start: startPolling } = usePolling()
let stopBatchPolling = null

const executableCount = computed(() => preview.value?.items?.filter(item => item.executable).length || 0)

async function loadProjects() {
  try { projects.value = await fetchScriptProjects() } catch (error) { ElMessage.error(errorMessage(error, '加载剧本失败')) }
}

onMounted(loadProjects)

function selectFiles(event) {
  files.value = Array.from(event.target.files || []).filter(file => file.name.toLowerCase().endsWith('.srt'))
  preview.value = null
}

async function loadPreview() {
  if (!projectId.value || !files.value.length) return
  loading.value = true
  try { preview.value = await previewSrtBatch(projectId.value, files.value) }
  catch (error) { ElMessage.error(errorMessage(error, '匹配预览失败')) }
  finally { loading.value = false }
}

function modeLabel(item) { return item.max_chars === 12 ? '横屏 / 12 字' : '竖屏 / 9 字' }

async function confirmBatch() {
  if (!executableCount.value) return
  submitting.value = true
  try {
    const data = await createSrtBatch(projectId.value, files.value)
    ElMessage.success(`已创建 ${data.valid_count} 个批量任务`)
    await refreshBatch(data.batch_id)
    stopBatchPolling?.()
    stopBatchPolling = startPolling(() => refreshBatch(data.batch_id), {
      intervalMs: 3000,
      isTerminal: data => ['completed', 'failed', 'cancelled'].includes(data?.batch?.status),
    })
  } catch (error) { ElMessage.error(errorMessage(error, '创建批量任务失败')) }
  finally { submitting.value = false }
}

async function refreshBatch(batchId) {
  const data = await fetchSrtBatch(batchId)
  await syncBatchJobs(data.items)
  preview.value = { ...preview.value, batch: data.batch, items: data.items.map(item => ({ ...item, executable: !['failed', 'cancelled'].includes(item.status) })) }
  return data
}

// 批次接口只返回 job_id；将已调度的任务补充到全局字幕任务列表，
// 后续轮询到新调度的项目时也会自动显示。
async function syncBatchJobs(items) {
  await Promise.all(items.filter(item => item.job_id).map(async item => {
    try {
      const job = await fetchJob(item.job_id)
      jobsStore.upsertJob({ ...job, type: 'subtitle' })
      if (['pending', 'running'].includes(job.status)) jobsStore.pollJob(job.job_id)
    } catch {
      // 单个任务同步失败不应中断批次进度刷新，下一次轮询会重试。
    }
  }))
}
</script>

<template>
  <div class="batch-panel">
    <div class="batch-head"><h3>批量 SRT 校对</h3><span>数字文件名将自动匹配剧本集数</span></div>
    <label class="file-input-wrapper">
      <input ref="input" aria-label="批量 SRT 文件" type="file" accept=".srt" multiple @change="selectFiles" />
      <span class="file-label">选择文件</span>
      <span class="file-name">{{ files.length ? `已选择 ${files.length} 个文件` : '未选择任何文件' }}</span>
    </label>
    <div class="batch-controls">
      <el-select v-model="projectId" filterable placeholder="选择剧本" @change="preview = null">
        <el-option v-for="project in projects" :key="project.id" :label="`${project.title}（${project.episode_count}集）`" :value="project.id" />
      </el-select>
      <div class="batch-actions">
        <button class="batch-action secondary" :disabled="!projectId || !files.length || loading" @click="loadPreview">{{ loading ? '匹配中…' : '生成匹配预览' }}</button>
        <button class="batch-action" :disabled="!executableCount || submitting" @click="confirmBatch">{{ submitting ? '创建中…' : `一键执行 (${executableCount})` }}</button>
      </div>
    </div>
    <p v-if="files.length" class="file-summary">已选择 {{ files.length }} 个 SRT 文件；确认后将默认使用 AI 对照对应集剧本校对。</p>
    <div v-if="preview?.batch" class="progress">批量进度：{{ preview.batch.completed_count + preview.batch.failed_count }} / {{ preview.batch.valid_count }}（失败 {{ preview.batch.failed_count }}）</div>
    <div v-if="preview?.items?.length" class="batch-table">
      <div class="batch-row batch-label"><span>文件</span><span>集数</span><span>匹配剧本</span><span>规则</span><span>状态</span></div>
      <div v-for="item in preview.items" :key="item.id || item.filename" class="batch-row" :class="{ invalid: item.executable === false }">
        <span>{{ item.filename }}</span><span>{{ item.episode_no ?? '—' }}</span><span>{{ item.episode_title || item.script_episode_title || '—' }}</span><span>{{ item.max_chars ? modeLabel(item) : '—' }}</span><span>{{ item.reason || item.error || item.status || '可执行' }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.batch-panel {
  display: grid;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid var(--qc-border-subtle, #e5e7eb);
}

.batch-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}

.batch-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--qc-text, #1f2937);
}

.batch-head span,
.file-summary {
  margin: 0;
  font-size: 12px;
  color: var(--qc-text-dim, #6b7280);
}

/* 文件选择区 */
.file-input-wrapper {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border: 1px dashed var(--qc-border-subtle, #e5e7eb);
  border-radius: 8px;
  background: var(--qc-raised, #f9fafb);
  cursor: pointer;
  transition: all 0.2s ease;
  width: 100%;
  box-sizing: border-box;
}

.file-input-wrapper:hover {
  border-color: var(--qc-amber, #2a6eb4);
  background: var(--qc-primary-soft);
}

.file-input-wrapper input[type="file"] {
  display: none;
}

.file-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--qc-amber, #2a6eb4);
  white-space: nowrap;
}

.file-name {
  font-size: 12px;
  color: var(--qc-text-dim, #6b7280);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 控制区 — 两行布局，避免挤压 */
.batch-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.batch-controls .el-select {
  width: 100%;
  max-width: 280px;
}

.batch-actions {
  display: flex;
  gap: 8px;
  width: 100%;
}

.batch-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  padding: 0 20px;
  border: none;
  border-radius: 8px;
  background: var(--qc-amber, #2a6eb4);
  color: var(--qc-on-primary, #fff);
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: all 0.2s ease;
  min-width: 120px;
}

.batch-action.secondary {
  background: var(--qc-raised, #fff);
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
  color: var(--qc-text, #1f2937);
}

.batch-action:hover:not(:disabled) {
  opacity: 0.9;
  transform: translateY(-1px);
}

.batch-action:disabled {
  opacity: 0.5;
  cursor: not-allowed;
  transform: none;
}

.progress {
  padding: 10px 14px;
  border-radius: 8px;
  background: var(--qc-primary-soft);
  color: var(--qc-amber, #2a6eb4);
  font-size: 12px;
  font-weight: 600;
}

.batch-table {
  overflow: auto;
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
  border-radius: 8px;
}

.batch-row {
  display: grid;
  grid-template-columns: 1.2fr 60px 1fr 110px 1.2fr;
  gap: 8px;
  min-width: 640px;
  padding: 10px 12px;
  border-top: 1px solid var(--qc-border-subtle, #e5e7eb);
  color: var(--qc-text-dim, #6b7280);
  font-size: 12px;
  align-items: center;
}

.batch-row:first-child {
  border-top: 0;
}

.batch-label {
  color: var(--qc-text-muted, #8b95a5);
  font-size: 11px;
  font-weight: 600;
  background: var(--qc-raised, #f9fafb);
}

.invalid {
  color: var(--qc-error, #ff4d4f);
  background: var(--qc-error-soft, #fff1f0);
}

@media (max-width: 640px) {
  .batch-controls {
    flex-direction: column;
    align-items: stretch;
  }
  .batch-controls .el-select {
    max-width: none;
  }
}
</style>
