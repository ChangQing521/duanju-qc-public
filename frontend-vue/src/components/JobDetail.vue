<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useJobsStore } from '../stores/jobs'
import { fetchJobVideo } from '../api'
import ResultGroup from './ResultGroup.vue'

const jobsStore = useJobsStore()
const job = computed(() => jobsStore.selectedJob)
const result = computed(() => job.value?.result || null)
const summary = computed(() => result.value?.summary || {})
const subtitleQc = computed(() => result.value?.subtitle_qc || null)
const qcDiagnostics = computed(() => subtitleQc.value?.diagnostics || {})
const qcCorrections = computed(() => subtitleQc.value?.corrections || [])

const jobType = computed(() => job.value?.type || 'video')
const videoRef = ref(null)
const videoUrl = ref('')
const pendingSeekMs = ref(null)
let videoRequestId = 0

watch(() => job.value?.job_id, async (jobId) => {
  const requestId = ++videoRequestId
  if (videoUrl.value) URL.revokeObjectURL(videoUrl.value)
  videoUrl.value = ''
  pendingSeekMs.value = null
  if (!jobId || jobType.value !== 'video') return
  try {
    const blob = await fetchJobVideo(jobId)
    if (requestId !== videoRequestId) return
    videoUrl.value = URL.createObjectURL(blob)
  } catch {
    // Older jobs may not have a retained source video.
  }
}, { immediate: true })

onBeforeUnmount(() => {
  videoRequestId++
  if (videoUrl.value) URL.revokeObjectURL(videoUrl.value)
})

const metricCards = computed(() => {
  const s = summary.value
  const specs = result.value?.video_specs
  const isVideo = jobType.value === 'video'
  const cards = []

  if (isVideo) {
    if (specs) {
      cards.push({ label: '帧率', value: `${specs.fps}`, unit: 'fps', ok: Math.abs(specs.fps - 25) < 0.1 })
      cards.push({ label: '分辨率', value: `${specs.width}×${specs.height}`, ok: (specs.width === 1080 && specs.height === 1920) || (specs.width === 1920 && specs.height === 1080) })
    }
    cards.push({ label: '规格', value: s.video_spec_issues || 0, ok: !(s.video_spec_issues), isCount: true })
  }

  cards.push({ label: '字幕超长', value: s.subtitle_length_violations || 0, ok: !(s.subtitle_length_violations), isCount: true })
  cards.push({ label: '字幕', value: s.subtitle_count || 0, ok: true, isCount: true })
  cards.push({ label: 'AI', value: qcCorrections.value.length, ok: !qcCorrections.value.length, isCount: true })
  if (subtitleQc.value) {
    cards.push({ label: '复核', value: qcDiagnostics.value.needs_review?.length || 0, ok: !(qcDiagnostics.value.needs_review?.length), isCount: true })
  }
  return cards
})

function statusLabel(s) {
  return { pending: '等待', running: '运行中', completed: '完成', failed: '失败', cancelled: '取消' }[s] || s
}

function formatEta(s) {
  if (!s || s <= 0) return '0s'
  const m = Math.floor(s / 60)
  return m ? `${m}m${s % 60}s` : `${s}s`
}

function downloadCorrectedSrt() {
  const content = subtitleQc.value?.corrected_srt || result.value?.corrected_srt
  if (!content) return
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = correctedSrtName()
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

function correctedSrtName() {
  const name = (job.value?.name || '').trim()
  if (!name) return 'corrected.srt'
  if (/\.srt$/i.test(name)) return name
  return `${name.replace(/\.[^/.\\]+$/, '') || name}.srt`
}

function downloadSrt(content, suffix = '') {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  const baseName = (job.value?.name || '').replace(/\.[^/.]+$/, '') || 'output'
  a.download = `${baseName}${suffix}.srt`
  document.body.appendChild(a); a.click(); a.remove()
  URL.revokeObjectURL(url)
}

function downloadAlignmentJson() {
  const chars = result.value?.aligned_chars
  if (!chars?.length) return
  const blob = new Blob([JSON.stringify({
    asr: result.value?.asr || {},
    alignment: result.value?.alignment || {},
    characters: chars,
  }, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  const baseName = (job.value?.name || '').replace(/\.[^/.]+$/, '') || 'output'
  a.download = `${baseName}_字级时间戳.json`
  document.body.appendChild(a); a.click(); a.remove()
  URL.revokeObjectURL(url)
}

async function seekVideo(ms) {
  pendingSeekMs.value = ms
  await nextTick()
  const video = videoRef.value
  if (!video) return
  video.currentTime = ms / 1000
  video.play().catch(() => {})
}

async function handleRetry() {
  if (!job.value) return
  try {
    await jobsStore.retryJob(job.value.job_id)
  } catch (e) {
    console.error('Retry failed:', e)
  }
}
</script>

<template>
  <div class="detail-pane">
    <!-- Empty state -->
    <template v-if="!job">
      <div class="empty-state">
        <div class="empty-icon-wrap">
          <span class="empty-icon">▶</span>
        </div>
        <p class="empty-title">选择任务查看详情</p>
        <p class="empty-hint">提交视频或字幕开始检测</p>
      </div>
    </template>

    <!-- Failed -->
    <template v-else-if="job.status === 'failed'">
      <div class="detail-header">
        <h2>{{ job.name || `任务 ${job.job_id.slice(0, 6)}` }}</h2>
        <div class="header-tags">
          <span v-if="job.device" class="device-tag">{{ job.device }}</span>
          <span class="status-tag tag-red">失败</span>
        </div>
      </div>

      <div class="error-box">
        <span class="error-icon">!</span>
        <span>{{ job.error || '任务执行失败' }}</span>
      </div>

      <div class="retry-row">
        <button class="retry-btn" @click="handleRetry">
          <span class="retry-icon">↻</span> 重试任务
        </button>
      </div>
    </template>

    <!-- Running -->
    <template v-else-if="job.status === 'running' || job.status === 'pending'">
      <div class="detail-header">
        <h2>{{ job.name || `任务 ${job.job_id.slice(0, 6)}` }}</h2>
        <div class="header-tags">
          <span v-if="job.device" class="device-tag">{{ job.device }}</span>
          <span class="status-tag tag-amber">{{ statusLabel(job.status) }}</span>
        </div>
      </div>
      <div class="running-info">
        <div class="running-stats">
          <div class="stat">
            <span class="stat-val">{{ Math.round((job.progress || 0) * 100) }}%</span>
            <span class="stat-label">进度</span>
          </div>
          <div class="stat">
            <span class="stat-val">{{ job.eta_seconds != null ? formatEta(job.eta_seconds) : '—' }}</span>
            <span class="stat-label">剩余</span>
          </div>
        </div>
        <div class="steps-list">
          <div v-for="step in (job.steps || [])" :key="step.name" class="step-row stagger-item">
            <div class="step-top">
              <span class="step-name">{{ step.name }}</span>
              <span class="step-meta">{{ statusLabel(step.status) }} · {{ Math.round((step.progress || 0) * 100) }}%</span>
            </div>
            <div class="step-bar">
              <div class="step-bar-fill" :style="{ width: Math.round((step.progress || 0) * 100) + '%' }"></div>
            </div>
            <p v-if="step.message" class="step-message">{{ step.message }}</p>
          </div>
        </div>
      </div>
    </template>

    <!-- Completed -->
    <template v-else-if="job.status === 'completed' && result">
      <div class="detail-header">
        <h2>{{ job.name }}</h2>
        <div class="header-tags">
          <span v-if="job.device" class="device-tag">{{ job.device }}</span>
          <span class="status-tag tag-green">完成</span>
        </div>
      </div>

      <!-- ASR Result -->
      <template v-if="result.raw_srt">
        <div class="metrics-grid">
          <div class="metric stagger-item">
            <span class="metric-val">{{ result.segments?.length || 0 }}</span>
            <span class="metric-label">识别条数</span>
            <span class="metric-status pass">OK</span>
          </div>
          <div class="metric stagger-item" :class="{ 'metric-fail': result.subtitle_length_violations?.length }">
            <span class="metric-val" :class="{ 'val-fail': result.subtitle_length_violations?.length }">{{ result.subtitle_length_violations?.length || 0 }}</span>
            <span class="metric-label">字数超标</span>
            <span class="metric-status" :class="result.subtitle_length_violations?.length ? 'fail' : 'pass'">
              {{ result.subtitle_length_violations?.length ? 'FAIL' : 'PASS' }}
            </span>
          </div>
          <div class="metric stagger-item" :class="{ 'metric-fail': qcCorrections.length }">
            <span class="metric-val" :class="{ 'val-fail': qcCorrections.length }">{{ qcCorrections.length }}</span>
            <span class="metric-label">AI 校对</span>
            <span class="metric-status" :class="qcCorrections.length ? 'fail' : 'pass'">
              {{ qcCorrections.length ? 'FIX' : 'PASS' }}
            </span>
          </div>
          <div v-if="subtitleQc" class="metric stagger-item" :class="{ 'metric-fail': subtitleQc.status !== 'success' }">
            <span class="metric-val" :class="{ 'val-fail': subtitleQc.status !== 'success' }">{{ subtitleQc.status }}</span>
            <span class="metric-label">校对状态</span>
            <span class="metric-status" :class="subtitleQc.status === 'success' ? 'pass' : 'fail'">
              {{ subtitleQc.status === 'success' ? 'PASS' : 'REVIEW' }}
            </span>
          </div>
          <div v-if="result.aligned_chars?.length" class="metric stagger-item">
            <span class="metric-val">{{ result.alignment?.char_count || result.aligned_chars.length }}</span>
            <span class="metric-label">字级对齐</span>
            <span class="metric-status pass">QWEN</span>
          </div>
        </div>

        <div class="download-row">
          <button class="dl-btn" @click="downloadSrt(result.raw_srt, '_原始')">
            <span class="dl-icon">↓</span> 原始 SRT
          </button>
          <button v-if="result.corrected_srt && result.corrected_srt !== result.raw_srt" class="dl-btn" @click="downloadSrt(result.corrected_srt, '_修正')">
            <span class="dl-icon">↓</span> 修正 SRT
          </button>
          <button v-if="result.aligned_chars?.length" class="dl-btn" @click="downloadAlignmentJson">
            <span class="dl-icon">↓</span> 字级时间戳 JSON
          </button>
        </div>

        <div class="results-stack">
          <ResultGroup v-if="result.subtitle_length_violations?.length" title="字数超标" :items="result.subtitle_length_violations" type="subtitle" @seek="seekVideo" />
          <ResultGroup v-if="qcCorrections.length" title="AI 校对" :items="qcCorrections" type="ai" @seek="seekVideo" />
        </div>

        <div class="srt-preview">
          <div class="preview-header">SRT 预览</div>
          <pre>{{ result.corrected_srt || result.raw_srt }}</pre>
        </div>
      </template>

      <!-- Video Detection Result -->
      <template v-else>
        <div v-if="jobType === 'video' && videoUrl" class="video-preview">
          <div class="preview-header">
            <span>视频预览</span>
            <span v-if="pendingSeekMs != null">{{ (pendingSeekMs / 1000).toFixed(3) }}s</span>
          </div>
          <video ref="videoRef" :src="videoUrl" controls preload="metadata" />
        </div>

        <div class="metrics-grid">
          <div v-for="(card, idx) in metricCards" :key="idx" class="metric stagger-item" :class="{ 'metric-fail': !card.ok && card.isCount && card.value > 0 }">
            <span class="metric-val" :class="{ 'val-fail': !card.ok && card.isCount && card.value > 0 }">
              {{ card.value }}<small v-if="card.unit">{{ card.unit }}</small>
            </span>
            <span class="metric-label">{{ card.label }}</span>
            <span class="metric-status" :class="card.ok ? 'pass' : (card.isCount && card.value > 0 ? 'fail' : 'pass')">
              {{ card.ok ? 'PASS' : (card.isCount && card.value > 0 ? 'FAIL' : 'PASS') }}
            </span>
          </div>
        </div>

        <div v-if="subtitleQc?.corrected_srt || result.corrected_srt" class="download-row">
          <button class="dl-btn" @click="downloadCorrectedSrt">
            <span class="dl-icon">↓</span> 下载修正版 SRT
          </button>
        </div>

        <div class="results-stack">
          <ResultGroup v-if="jobType === 'video'" title="视频规格" :items="result.video_spec_issues || []" type="spec" @seek="seekVideo" />
          <ResultGroup v-if="jobType === 'video'" title="黑帧" :items="result.black_segments || []" type="black" @seek="seekVideo" />
          <ResultGroup v-if="jobType === 'video'" title="夹帧 / 闪帧" :items="result.flash_frames || []" type="flash" @seek="seekVideo" />
          <ResultGroup title="字幕超长" :items="result.subtitle_length_violations || []" type="subtitle" @seek="seekVideo" />
          <ResultGroup title="AI 校对" :items="qcCorrections" type="ai" @seek="seekVideo" />
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.detail-pane {
  background: var(--qc-surface);
  border: 1px solid var(--qc-border-subtle);
  border-radius: 12px;
  padding: 18px;
  min-height: 400px;
}

/* Empty */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 80px 20px;
  text-align: center;
}
.empty-icon-wrap {
  width: 56px; height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  background: var(--qc-raised);
  border: 1px solid var(--qc-border-subtle);
  margin-bottom: 16px;
}
.empty-icon { font-size: 20px; color: var(--qc-text-muted); }
.empty-title { margin: 0 0 4px; font-size: 15px; font-weight: 600; color: var(--qc-text-dim); }
.empty-hint { margin: 0; font-size: 12px; color: var(--qc-text-muted); }

/* Header */
.detail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.detail-header h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.2px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.header-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.device-tag {
  font-size: 10px;
  font-weight: 600;
  color: var(--qc-text-muted);
  background: var(--qc-raised);
  border: 1px solid var(--qc-border-subtle);
  padding: 2px 8px;
  border-radius: 100px;
}
.status-tag {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.5px;
  text-transform: uppercase;
  padding: 3px 10px;
  border-radius: 100px;
  flex-shrink: 0;
}
.tag-amber { background: var(--qc-amber-dim); color: var(--qc-amber); }
.tag-green { background: var(--qc-green-dim); color: var(--qc-green); }
.tag-red { background: var(--qc-red-dim); color: var(--qc-red); }

/* Error */
.error-box {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--qc-red-dim);
  border: 1px solid rgba(217,72,72,0.2);
  color: var(--qc-red);
  font-size: 13px;
  font-weight: 500;
}
.error-icon {
  width: 20px; height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--qc-red);
  color: #fff;
  font-size: 12px;
  font-weight: 800;
  flex-shrink: 0;
}

/* Retry */
.retry-row {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
.retry-icon { font-size: 16px; }

/* Running */
.running-info { display: grid; gap: 16px; }
.running-stats {
  display: flex;
  gap: 12px;
}
.stat {
  flex: 1;
  padding: 12px;
  border-radius: 8px;
  background: var(--qc-raised);
  border: 1px solid var(--qc-border-subtle);
  text-align: center;
}
.stat-val {
  display: block;
  font-size: 22px;
  font-weight: 800;
  font-family: "SF Mono", "Consolas", monospace;
  color: var(--qc-amber);
}
.stat-label {
  display: block;
  margin-top: 2px;
  font-size: 10px;
  font-weight: 600;
  color: var(--qc-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.steps-list { display: grid; gap: 8px; }
.step-row {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--qc-raised);
  border: 1px solid var(--qc-border-subtle);
}
.step-top {
  display: flex;
  justify-content: space-between;
  margin-bottom: 6px;
  font-size: 12px;
}
.step-name { font-weight: 600; color: var(--qc-text); }
.step-meta { color: var(--qc-text-muted); font-family: "SF Mono", "Consolas", monospace; font-size: 11px; }
.step-bar {
  height: 3px;
  border-radius: 100px;
  background: var(--qc-border-subtle);
  overflow: hidden;
}
.step-bar-fill {
  height: 100%;
  border-radius: 100px;
  background: var(--qc-amber);
  transition: width 0.4s ease;
}
.step-message {
  margin: 6px 0 0;
  color: var(--qc-text-muted);
  font-size: 11px;
  line-height: 1.5;
}

/* Metrics */
.metrics-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(100px, 1fr));
  gap: 6px;
  margin-bottom: 16px;
}
.metric {
  padding: 10px;
  border-radius: 8px;
  background: var(--qc-raised);
  border: 1px solid var(--qc-border-subtle);
  text-align: center;
  position: relative;
}
.metric-fail {
  border-color: rgba(217,72,72,0.25);
}
.metric-val {
  display: block;
  font-size: 20px;
  font-weight: 800;
  font-family: "SF Mono", "Consolas", monospace;
  color: var(--qc-text);
  line-height: 1.2;
}
.metric-val small {
  font-size: 10px;
  font-weight: 600;
  color: var(--qc-text-muted);
  margin-left: 2px;
}
.val-fail { color: var(--qc-red); }
.metric-label {
  display: block;
  margin-top: 4px;
  font-size: 10px;
  font-weight: 600;
  color: var(--qc-text-muted);
  letter-spacing: 0.3px;
}
.metric-status {
  display: block;
  margin-top: 4px;
  font-size: 8px;
  font-weight: 800;
  letter-spacing: 1px;
  font-family: "SF Mono", "Consolas", monospace;
}
.metric-status.pass { color: var(--qc-green); }
.metric-status.fail { color: var(--qc-red); }

/* Download */
.download-row {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 16px;
}
.dl-icon { font-size: 16px; }

/* Results */
.results-stack {
  display: grid;
  gap: 8px;
}

.video-preview {
  margin-bottom: 16px;
  overflow: hidden;
  border: 1px solid var(--qc-border-subtle);
  border-radius: 8px;
  background: #000;
}
.video-preview .preview-header {
  display: flex;
  justify-content: space-between;
}
.video-preview video {
  display: block;
  width: 100%;
  max-height: 420px;
  background: #000;
}

/* SRT Preview */
.srt-preview {
  margin-top: 12px;
  border: 1px solid var(--qc-border-subtle);
  border-radius: 8px;
  overflow: hidden;
}
.preview-header {
  padding: 8px 12px;
  background: var(--qc-raised);
  font-size: 12px;
  font-weight: 700;
  color: var(--qc-text-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  border-bottom: 1px solid var(--qc-border-subtle);
}
.srt-preview pre {
  margin: 0;
  padding: 12px;
  max-height: 300px;
  overflow-y: auto;
  font-size: 12px;
  line-height: 1.8;
  color: var(--qc-text-dim);
  font-family: "SF Mono", "Consolas", monospace;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
