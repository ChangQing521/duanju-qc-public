<script setup>
import { computed, ref } from 'vue'
import { useJobsStore } from '../stores/jobs'
import { ElMessageBox, ElMessage } from 'element-plus'
import { downloadSelectedCorrectedSrt, errorMessage } from '../api'

const props = defineProps({
  type: { type: String, default: 'video' }
})

const jobsStore = useJobsStore()
const filter = ref('all')
const typeJobs = jobsStore.sortedJobsByType(props.type)

const filteredJobs = computed(() => {
  const list = typeJobs.value
  if (filter.value === 'all') return list
  if (filter.value === 'running') return list.filter(j => j.status === 'running' || j.status === 'pending')
  if (filter.value === 'completed') return list.filter(j => j.status === 'completed')
  if (filter.value === 'failed') return list.filter(j => j.status === 'failed')
  return list
})

const totalEta = computed(() => {
  const running = typeJobs.value.filter(j => j.status === 'running' || j.status === 'pending')
  const seconds = running.reduce((sum, j) => sum + (j.eta_seconds || 0), 0)
  return formatEta(seconds)
})

const counts = computed(() => {
  const all = typeJobs.value
  return {
    all: all.length,
    running: all.filter(j => j.status === 'running' || j.status === 'pending').length,
    completed: all.filter(j => j.status === 'completed').length,
    failed: all.filter(j => j.status === 'failed').length,
  }
})

function formatEta(s) {
  if (!s || s <= 0) return '0s'
  const m = Math.floor(s / 60)
  return m ? `${m}m${s % 60}s` : `${s}s`
}

function statusDotClass(status) {
  return { pending: 'dot-idle', running: 'dot-amber', completed: 'dot-green', failed: 'dot-red', cancelled: 'dot-idle' }[status] || 'dot-idle'
}

function statusLabel(s) {
  return { pending: '等待', running: '运行中', completed: '完成', failed: '失败', cancelled: '取消' }[s] || s
}

function hasIssues(job) {
  if (job.status !== 'completed' || !job.result) return false
  const s = job.result.summary || {}
  return (s.video_spec_issues || 0) > 0
    || (s.subtitle_length_violations || 0) > 0 || (s.subtitle_qc_corrections || 0) > 0
}

function issueCount(job) {
  if (!job.result?.summary) return 0
  const s = job.result.summary
  return (s.video_spec_issues || 0)
    + (s.subtitle_length_violations || 0) + (s.subtitle_qc_corrections || 0)
}

function formatPercent(job) {
  return Math.round((job.progress || 0) * 100)
}

function currentStepMessage(job) {
  const step = (job.steps || []).find(item => item.status === 'running' && item.message)
  return step?.message || ''
}

function formatTime(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `${hh}:${mm}`
}

const canDownloadAllSrt = computed(() => {
  return filteredJobs.value.some(j =>
    j.status === 'completed' && j.result?.corrected_srt
  )
})

const downloadingAllSrt = ref(false)

async function handleDownloadAllSrt() {
  downloadingAllSrt.value = true
  try {
    const jobIds = filteredJobs.value.map(job => job.job_id)
    const blob = await downloadSelectedCorrectedSrt(jobIds)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = '当前列表修正SRT.zip'
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    ElMessage.success('下载完成')
  } catch (e) {
    ElMessage.error(errorMessage(e, '下载失败'))
  } finally {
    downloadingAllSrt.value = false
  }
}

async function handleCancel(jobId, evt) {
  evt.stopPropagation()
  try {
    await ElMessageBox.confirm('确定取消该任务？', '取消任务', { confirmButtonText: '取消任务', cancelButtonText: '返回', type: 'warning' })
    await jobsStore.cancelJobById(jobId)
  } catch {}
}

async function handleDelete(jobId, evt) {
  evt.stopPropagation()
  try {
    await ElMessageBox.confirm('删除此任务记录？', '删除', { confirmButtonText: '删除', cancelButtonText: '返回', type: 'warning' })
    await jobsStore.deleteJobById(jobId)
  } catch {}
}

async function handleClearFinished() {
  const count = counts.value.completed + counts.value.failed
  if (!count) return
  try {
    await ElMessageBox.confirm(`清除 ${count} 条已完成记录？`, '清除历史', { confirmButtonText: '清除', cancelButtonText: '返回', type: 'warning' })
    await jobsStore.clearFinishedByType(props.type)
    ElMessage.success('历史记录已清除')
  } catch {}
}
</script>

<template>
  <div class="job-rail">
    <!-- Header -->
    <div class="rail-header">
      <h2>任务队列</h2>
      <span class="count-badge">{{ counts.all }}</span>
    </div>

    <!-- Filters -->
    <div class="filter-row">
      <button
        v-for="f in [
          { key: 'all', label: '全部', count: counts.all },
          { key: 'running', label: '运行', count: counts.running },
          { key: 'completed', label: '完成', count: counts.completed },
          { key: 'failed', label: '失败', count: counts.failed },
        ]"
        :key="f.key"
        class="filter-btn"
        :class="{ active: filter === f.key }"
        @click="filter = f.key"
      >
        {{ f.label }}
        <span class="filter-count">{{ f.count }}</span>
      </button>
    </div>

    <!-- ETA bar -->
    <transition name="fade">
      <div v-if="counts.running" class="eta-bar">
        <span class="eta-dot"></span>
        <span>{{ counts.running }} 运行中 · 剩余 {{ totalEta }}</span>
      </div>
    </transition>

    <!-- Actions row -->
    <div class="actions-row">
      <button v-if="canDownloadAllSrt" class="download-all-btn" :disabled="downloadingAllSrt" @click="handleDownloadAllSrt">
        {{ downloadingAllSrt ? '下载中…' : '↓ 全部修正SRT' }}
      </button>
      <button v-if="counts.completed + counts.failed > 0" class="clear-btn" @click="handleClearFinished">
        清除已完成
      </button>
    </div>

    <!-- Job list -->
    <div class="job-scroll">
      <div v-if="!filteredJobs.length" class="empty-state">
        <span class="empty-icon">∅</span>
        <span>暂无任务</span>
      </div>

      <TransitionGroup name="fade" tag="div" class="job-list-inner">
        <div
          v-for="job in filteredJobs"
          :key="job.job_id"
          class="job-card stagger-item"
          :class="{ 'job-card-active': job.job_id === jobsStore.selectedJobId, 'has-issue': hasIssues(job), 'is-failed': job.status === 'failed' }"
          @click="jobsStore.selectJob(job.job_id)"
        >
          <div class="card-top">
            <span class="card-dot" :class="statusDotClass(job.status)"></span>
            <span class="card-name">{{ job.name || `任务 ${job.job_id.slice(0, 6)}` }}</span>
            <span v-if="hasIssues(job)" class="issue-badge">{{ issueCount(job) }}</span>
            <button v-if="job.status === 'running' || job.status === 'pending'" class="card-action" @click="handleCancel(job.job_id, $event)" title="取消">
              ✕
            </button>
            <button v-else class="card-action" @click="handleDelete(job.job_id, $event)" title="删除">
              ✕
            </button>
          </div>
          <div class="card-meta">
            <span class="meta-status">{{ statusLabel(job.status) }}</span>
            <span v-if="job.device" class="meta-device">{{ job.device }}</span>
            <span class="meta-time">{{ formatTime(job.updated_at) }}</span>
            <span class="meta-pct">{{ formatPercent(job) }}%</span>
          </div>
          <div class="card-bar">
            <div
              class="bar-fill"
              :class="{ 'bar-amber': job.status === 'running', 'bar-green': job.status === 'completed', 'bar-red': job.status === 'failed' }"
              :style="{ width: formatPercent(job) + '%' }"
            ></div>
          </div>
          <p v-if="currentStepMessage(job)" class="card-stage">{{ currentStepMessage(job) }}</p>
        </div>
      </TransitionGroup>
    </div>
  </div>
</template>

<style scoped>
.job-rail {
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: var(--card-radius);
  box-shadow: var(--shadow-sm);
  padding: var(--space-card);
  display: grid;
  gap: 12px;
  align-content: start;
  transition: box-shadow var(--ease);
}
.job-rail:hover { box-shadow: var(--shadow-md); }

.rail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

h2 {
  margin: 0;
  font-size: var(--text-section);
  font-weight: var(--weight-section);
  letter-spacing: -0.2px;
  color: var(--text);
}

.count-badge {
  font-size: var(--text-caption);
  font-weight: 700;
  color: var(--text-secondary);
  background: var(--bg-subtle);
  padding: 2px 10px;
  border-radius: var(--chip-radius);
  font-family: var(--font-mono);
}

/* Filters */
.filter-row {
  display: flex;
  gap: 6px;
}
.filter-count {
  font-family: var(--font-mono);
  font-size: 10px;
  opacity: 0.75;
}

/* ETA */
.eta-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: var(--btn-radius);
  background: var(--primary-soft);
  border: 1px solid color-mix(in srgb, var(--primary) 25%, transparent);
  font-size: var(--text-caption);
  font-weight: 600;
  color: var(--primary);
}
.eta-dot {
  width: 6px; height: 6px;
  border-radius: 50%;
  background: var(--primary);
  animation: dot-pulse 2s ease infinite;
}
@keyframes dot-pulse { 0%,100%{opacity:1} 50%{opacity:0.4} }

/* Actions row */
.actions-row {
  display: flex;
  gap: 6px;
  justify-content: flex-end;
}

/* Download all */
.download-all-btn:hover:not(:disabled) {
  background: color-mix(in srgb, var(--primary) 22%, transparent);
  box-shadow: var(--shadow-hover);
}

/* Clear */

/* Scroll area */
.job-scroll {
  max-height: calc(100vh - 340px);
  overflow-y: auto;
  margin: 0 -4px;
  padding: 0 4px;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 40px 16px;
  color: var(--text-muted);
  font-size: 13px;
}
.empty-icon { font-size: 24px; opacity: 0.4; }

.job-list-inner {
  display: grid;
  gap: 8px;
}

/* Job card */
.job-card {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--btn-radius);
  background: var(--bg-subtle);
  cursor: pointer;
  transition: border-color var(--ease), box-shadow var(--ease), transform var(--ease), background-color var(--ease);
}
.job-card:hover {
  border-color: color-mix(in srgb, var(--primary) 35%, var(--border));
  box-shadow: var(--shadow-sm);
  transform: translateY(-1px);
}
.job-card.has-issue {
  animation: issue-pulse 3s ease infinite;
}
@keyframes issue-pulse {
  0%,100% { box-shadow: inset 3px 0 0 var(--error); }
  50% { box-shadow: inset 3px 0 0 var(--error), 0 0 8px var(--error-soft); }
}
.job-card.is-failed {
  border-color: color-mix(in srgb, var(--error) 30%, var(--border));
}

.card-top {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.card-dot {
  width: 7px; height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.dot-idle { background: var(--text-muted); }
.dot-amber { background: var(--primary); box-shadow: 0 0 0 3px var(--primary-soft); }
.dot-green { background: var(--success); box-shadow: 0 0 0 3px var(--success-soft); }
.dot-red { background: var(--error); box-shadow: 0 0 0 3px var(--error-soft); }

.card-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
}

.issue-badge {
  font-size: 10px;
  font-weight: 700;
  color: var(--error);
  background: var(--error-soft);
  padding: 1px 7px;
  border-radius: var(--chip-radius);
  font-family: var(--font-mono);
  flex-shrink: 0;
}
.job-card:hover .card-action { opacity: 1; }

.card-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  font-size: 11px;
  color: var(--text-muted);
}
.meta-status { font-weight: 600; color: var(--text-secondary); }
.meta-device {
  font-size: 10px; font-weight: 600; color: var(--text-muted);
  background: var(--bg-muted); padding: 1px 6px; border-radius: var(--chip-radius);
}
.meta-time { font-family: var(--font-mono); font-size: 10px; }
.meta-pct {
  margin-left: auto;
  font-family: var(--font-mono);
  font-weight: 700;
  color: var(--text-secondary);
}

.card-bar {
  height: 4px;
  border-radius: var(--chip-radius);
  background: var(--bg-muted);
  overflow: hidden;
}
.card-stage {
  margin: 6px 0 0;
  color: var(--text-muted);
  font-size: 11px;
  line-height: 1.4;
}
.bar-fill {
  height: 100%;
  border-radius: var(--chip-radius);
  transition: width 0.4s ease;
}
.bar-amber { background: var(--primary); }
.bar-green { background: var(--success); }
.bar-red { background: var(--error); }
</style>
