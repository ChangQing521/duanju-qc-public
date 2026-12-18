<template>
  <div class="page-shell">
    <AppHeader>
      <template #nav>
        <button class="back-btn" @click="router.push('/')">
          <span class="back-icon">←</span>
          <span>首页</span>
          <span class="crumb-sep">/</span>
          <span class="crumb-current">人声分离</span>
        </button>
      </template>
    </AppHeader>
    <div class="vocal-separation-page">
    <el-card class="upload-card">
      <template #header>
        <div class="card-header">
          <span>视频人声分离</span>
          <el-tag type="success" v-if="gpuInfo.cuda_available">
            GPU: {{ gpuInfo.gpu_name }} ({{ gpuInfo.gpu_memory_gb }}GB)
          </el-tag>
        </div>
      </template>

      <!-- 上传区域 -->
      <el-upload
        ref="uploadRef"
        class="upload-area"
        drag
        multiple
        :auto-upload="false"
        :on-change="handleFileChange"
        :on-remove="handleFileRemove"
        :file-list="fileList"
        accept="video/*,audio/*"
        :limit="20"
      >
        <div class="upload-content">
          <el-icon class="el-icon--upload"><Upload /></el-icon>
          <div class="el-upload__text">
            <p class="upload-title">拖拽视频/音频文件到此处</p>
            <p class="upload-subtitle">或 <em>点击上传</em></p>
          </div>
        </div>
        <template #tip>
          <div class="el-upload__tip">
            支持 MP4, AVI, MKV, WAV, MP3 等格式，可批量上传（最多20个文件）
          </div>
        </template>
      </el-upload>

      <!-- 分离模式 -->
      <el-form :model="form" label-width="120px" class="separation-form">
        <el-form-item label="分离模式">
          <el-radio-group v-model="form.mode" class="mode-group">
            <el-radio-button value="vocals">
              <el-icon><Microphone /></el-icon>
              <span>仅人声</span>
            </el-radio-button>
            <el-radio-button value="no_vocals">
              <el-icon><Headset /></el-icon>
              <span>伴奏</span>
            </el-radio-button>
            <el-radio-button value="full_split">
              <el-icon><Operation /></el-icon>
              <span>完整分离</span>
            </el-radio-button>
          </el-radio-group>
        </el-form-item>

        <el-form-item label="AI 模型">
          <el-select v-model="form.model" class="model-select">
            <el-option
              v-for="model in models"
              :key="model.name"
              :label="model.description"
              :value="model.name"
            >
              <div class="model-option">
                <span>{{ model.description }}</span>
                <div class="model-tags">
                  <el-tag v-if="model.recommended" type="success" size="small" effect="dark">
                    {{ model.badge }}
                  </el-tag>
                  <el-tag v-else size="small" :type="model.quality === '最高' ? 'danger' : 'info'">
                    {{ model.badge }}
                  </el-tag>
                </div>
              </div>
            </el-option>
          </el-select>
          <div class="model-hint" v-if="form.model">
            <template v-if="form.model === 'htdemucs_ft'">
              ⭐ 推荐：质量最高，适合最终输出，处理时间较长
            </template>
            <template v-else-if="form.model === 'htdemucs'">
              ⚖️ 平衡：质量高，速度适中，适合日常使用
            </template>
            <template v-else-if="form.model === 'htdemucs_6s'">
              🎵 6轨：可分离鼓、贝斯、钢琴、吉他等独立音轨
            </template>
            <template v-else-if="form.model === 'mdx_extra'">
              🚀 快速：处理速度快，质量也不错
            </template>
          </div>
        </el-form-item>

        <el-form-item>
          <el-button
            type="primary"
            size="large"
            :loading="processing"
            :disabled="!fileList.length"
            @click="startSeparation"
          >
            <el-icon><VideoPlay /></el-icon>
            开始分离
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 任务列表 -->
    <el-card v-if="currentJobs.length > 0" class="progress-card">
      <template #header>
        <div class="card-header">
          <span>处理任务 ({{ currentJobs.length }})</span>
          <el-button v-if="processing" type="info" size="small" disabled>
            处理中...
          </el-button>
        </div>
      </template>

      <div class="jobs-list">
        <div
          v-for="job in currentJobs"
          :key="job.job_id"
          class="job-item"
          :class="{ active: selectedJob?.job_id === job.job_id }"
          @click="selectJob(job)"
        >
          <div class="job-info">
            <span class="job-name">{{ job.name }}</span>
            <el-tag :type="getStatusType(job.status)" size="small">
              {{ getStatusText(job.status) }}
            </el-tag>
          </div>
          <div class="job-progress" v-if="job.status === 'running'">
            <el-progress
              :percentage="Math.round(getJobProgress(job) * 100)"
              :stroke-width="8"
            />
          </div>
          <div class="job-actions" v-if="job.status === 'completed'">
            <el-button size="small" @click.stop="downloadAllFromJob(job)">
              <el-icon><Download /></el-icon>
              打包下载
            </el-button>
          </div>
        </div>
      </div>
    </el-card>

    <!-- 当前选中任务的进度详情 -->
    <el-card v-if="selectedJob && selectedJob.status === 'running'" class="progress-detail-card">
      <template #header>
        <div class="card-header">
          <span>{{ selectedJob.name }} - 处理进度</span>
        </div>
      </template>

      <div class="progress-content">
        <div v-for="step in selectedJob.steps" :key="step.name" class="step-item">
          <div class="step-header">
            <span class="step-name">{{ step.name }}</span>
            <span class="step-status">{{ getStatusText(step.status) }}</span>
          </div>
          <el-progress
            :percentage="Math.round(step.progress * 100)"
            :status="getProgressStatus(step.status)"
          />
        </div>
      </div>

      <el-alert
        v-if="selectedJob.status === 'failed'"
        :title="selectedJob.error || '处理失败'"
        type="error"
        show-icon
        class="error-alert"
      />
    </el-card>

    <!-- 分离结果 -->
    <el-card v-if="result && selectedJob?.status === 'completed'" class="result-card">
      <template #header>
        <div class="card-header">
          <span>{{ selectedJob.name }} - 分离结果</span>
          <el-button type="primary" @click="downloadAllFromJob(selectedJob)">
            <el-icon><Download /></el-icon>
            打包下载
          </el-button>
        </div>
      </template>

      <div class="result-grid">
        <div
          v-for="(file, stem) in result.files"
          :key="stem"
          v-show="file"
          class="result-item"
        >
          <div class="stem-header">
            <span class="stem-name">{{ getStemLabel(stem) }}</span>
          </div>

          <audio
            ref="audioRefs"
            :src="audioUrls[file] || ''"
            controls
            class="audio-player"
          />

          <el-button
            type="primary"
            size="small"
            @click="downloadFile(stem, file)"
            class="download-btn"
          >
            <el-icon><Download /></el-icon>
            下载
          </el-button>
        </div>
      </div>
    </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import AppHeader from '../components/AppHeader.vue'

const router = useRouter()
import {
  Upload,
  Microphone,
  Headset,
  Operation,
  VideoPlay,
  Download,
} from '@element-plus/icons-vue'
import { authFetch, errorMessage, fetchJob } from '../api'
import { usePolling } from '../composables/usePolling'

const uploadRef = ref(null)
const fileList = ref([])
const processing = ref(false)
const currentJobs = ref([])  // 支持多个任务
const selectedJob = ref(null) // 当前选中的任务
const result = ref(null)
const audioUrls = ref({})
const gpuInfo = ref({})
const models = ref([])
const { start: createPolling, stopAll: stopPolling } = usePolling()

const form = ref({
  mode: 'vocals',
  model: 'htdemucs_ft',
})

// 获取GPU信息和模型列表
onMounted(async () => {
  try {
    const [gpuRes, modelsRes] = await Promise.all([
      authFetch('/api/separate-vocals/gpu-info').then(r => r.json()),
      authFetch('/api/separate-vocals/models').then(r => r.json()),
    ])
    gpuInfo.value = gpuRes
    models.value = modelsRes.models
  } catch (err) {
    console.error('Failed to load info:', err)
  }
})

onUnmounted(() => {
  stopPolling()
  Object.values(audioUrls.value).forEach(url => window.URL.revokeObjectURL(url))
})

const handleFileChange = (file) => {
  // 支持多文件
  if (file && !fileList.value.some(f => f.name === file.name)) {
    fileList.value.push(file)
  }
}

const handleFileRemove = (file) => {
  fileList.value = fileList.value.filter(f => f.name !== file.name)
}

const removeAllFiles = () => {
  fileList.value = []
}

const startSeparation = async () => {
  if (!fileList.value.length) {
    ElMessage.warning('请先上传视频/音频文件')
    return
  }

  processing.value = true
  result.value = null
  currentJobs.value = []
  selectedJob.value = null

  try {
    const formData = new FormData()

    if (fileList.value.length === 1) {
      // 单文件上传
      formData.append('video', fileList.value[0].raw)
      formData.append('mode', form.value.mode)
      formData.append('model', form.value.model)

      const resp = await authFetch('/api/separate-vocals', {
        method: 'POST',
        body: formData,
      })

      if (!resp.ok) {
        const error = await resp.json()
        throw new Error(error.detail || '提交失败')
      }

      const res = await resp.json()

      const job = {
        job_id: res.job_id,
        name: res.name,
        status: 'running',
        steps: [
          { name: '音频提取', status: 'running', progress: 0 },
          { name: '人声分离', status: 'pending', progress: 0 },
        ],
      }
      currentJobs.value = [job]
      selectedJob.value = job
      startPolling(res.job_id)
    } else {
      // 批量上传
      for (const file of fileList.value) {
        formData.append('files', file.raw)
      }
      formData.append('mode', form.value.mode)
      formData.append('model', form.value.model)

      const resp = await authFetch('/api/separate-vocals/batch', {
        method: 'POST',
        body: formData,
      })

      if (!resp.ok) {
        const error = await resp.json()
        throw new Error(error.detail || '提交失败')
      }

      const res = await resp.json()

      for (const jobData of res.jobs) {
        const job = {
          job_id: jobData.job_id,
          name: jobData.name,
          status: 'running',
          steps: [
            { name: '音频提取', status: 'running', progress: 0 },
            { name: '人声分离', status: 'pending', progress: 0 },
          ],
        }
        currentJobs.value.push(job)
        startPolling(jobData.job_id)
      }

      if (currentJobs.value.length > 0) {
        selectedJob.value = currentJobs.value[0]
      }
    }

    ElMessage.success(`已提交 ${currentJobs.value.length} 个任务`)
  } catch (err) {
    ElMessage.error(errorMessage(err, '提交失败'))
    processing.value = false
  }
}

const startPolling = (jobId) => {
  createPolling(() => fetchJob(jobId), {
    onResult: async job => {

      // 更新任务列表中的对应任务
      const idx = currentJobs.value.findIndex(j => j.job_id === jobId)
      if (idx !== -1) {
        currentJobs.value[idx] = {
          ...currentJobs.value[idx],
          status: job.status,
          steps: job.steps?.map((step, i) => ({
            name: step.name || currentJobs.value[idx].steps[i]?.name,
            status: step.status,
            progress: step.progress || 0,
          })) || currentJobs.value[idx].steps,
          error: job.error,
          result: job.result,
        }

        // 如果是当前选中的任务，更新result
        if (selectedJob.value?.job_id === jobId && job.status === 'completed') {
          result.value = job.result
          await prepareAudioUrls(currentJobs.value[idx])
        }
      }

      // 检查是否所有任务都完成了
      const allDone = currentJobs.value.every(j =>
        j.status === 'completed' || j.status === 'failed' || j.status === 'cancelled'
      )

      if (allDone) {
        processing.value = false

        const completedCount = currentJobs.value.filter(j => j.status === 'completed').length
        const failedCount = currentJobs.value.filter(j => j.status === 'failed').length

        if (completedCount > 0) {
          ElMessage.success(`完成 ${completedCount} 个任务${failedCount > 0 ? `，${failedCount} 个失败` : ''}`)
        } else {
          ElMessage.error('所有任务都失败了')
        }
      }
    },
    // 临时网络故障不应该把尚在运行的分离任务标记为失败。
    onError: err => { console.error('Polling error:', err); return true },
  })
}

const selectJob = (job) => {
  selectedJob.value = job
  result.value = job.result || null
  if (job.status === 'completed') prepareAudioUrls(job)
}

const downloadAllFromJob = async (job) => {
  if (!job || job.status !== 'completed') return

  try {
    const response = await authFetch(`/api/separate-vocals/download-all/${job.job_id}`)
    if (!response.ok) throw new Error('Download failed')
    const url = window.URL.createObjectURL(await response.blob())

    const link = document.createElement('a')
    link.href = url
    link.download = `${job.name}_分离结果.zip`
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.URL.revokeObjectURL(url)

    ElMessage.success('开始下载...')
  } catch (err) {
    ElMessage.error('下载失败')
  }
}

const getJobProgress = (job) => {
  if (!job.steps || !job.steps.length) return 0
  return job.steps.reduce((sum, step) => sum + (step.progress || 0), 0) / job.steps.length
}

const getStemLabel = (stem) => {
  const labels = {
    vocals: '人声',
    no_vocals: '伴奏（无人声）',
    drums: '鼓',
    bass: '贝斯',
    other: '其他乐器',
  }
  return labels[stem] || stem
}

const prepareAudioUrls = async (job) => {
  Object.values(audioUrls.value).forEach(url => window.URL.revokeObjectURL(url))
  const urls = {}
  for (const [stem, filePath] of Object.entries(job.result?.files || {})) {
    if (!filePath) continue
    const response = await authFetch(`/api/separate-vocals/download/${job.job_id}/${stem}`)
    if (response.ok) urls[filePath] = window.URL.createObjectURL(await response.blob())
  }
  audioUrls.value = urls
}

const downloadFile = async (stem, filePath) => {
  try {
    const response = await authFetch(
      `/api/separate-vocals/download/${selectedJob.value?.job_id}/${stem}`
    )

    if (!response.ok) {
      throw new Error('下载失败')
    }

    const blob = await response.blob()
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', `${selectedJob.value?.name}_${stem}.wav`)
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.URL.revokeObjectURL(url)
  } catch (err) {
    ElMessage.error('下载失败')
  }
}

const downloadAll = async () => {
  if (!result.value?.files) return

  for (const [stem, file] of Object.entries(result.value.files)) {
    if (file) {
      await downloadFile(stem, file)
    }
  }
}

const getStatusType = (status) => {
  const types = {
    running: 'warning',
    completed: 'success',
    failed: 'danger',
    cancelled: 'info',
  }
  return types[status] || 'info'
}

const getStatusText = (status) => {
  const texts = {
    pending: '等待中',
    running: '处理中',
    completed: '已完成',
    failed: '失败',
    cancelled: '已取消',
  }
  return texts[status] || status
}

const getProgressStatus = (status) => {
  if (status === 'completed') return 'success'
  if (status === 'failed') return 'exception'
  return undefined
}
</script>

<style scoped>
.page-shell {
  min-height: 100vh;
  background: var(--qc-base, #f5f7fa);
  display: flex;
  flex-direction: column;
}
.vocal-separation-page {
  width: 100%;
  max-width: 900px;
  margin: 0 auto;
  padding: var(--section-gap, 24px) var(--space-3, 24px) var(--space-4, 32px);
  box-sizing: border-box;
}

.upload-card,
.progress-card,
.result-card {
  margin-bottom: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.upload-area {
  width: 100%;
}

.upload-area :deep(.el-upload-dragger) {
  padding: 60px 20px;
  min-height: 200px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.upload-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.upload-content .el-icon--upload {
  font-size: 48px;
  color: var(--qc-amber);
}

.upload-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--qc-text);
}

.upload-subtitle {
  margin: 4px 0 0;
  font-size: 14px;
  color: var(--qc-text-muted);
}

.upload-subtitle em {
  color: var(--qc-amber);
  font-style: normal;
}

.separation-form {
  margin-top: 20px;
}

.mode-group {
  display: flex;
  gap: 10px;
}

.mode-group .el-radio-button {
  flex: 1;
}

.mode-group .el-radio-button :deep(.el-radio-button__inner) {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
}

.model-select {
  width: 100%;
}

.model-option {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
}

.model-tags {
  display: flex;
  gap: 5px;
}

.model-hint {
  margin-top: 8px;
  font-size: 13px;
  color: #909399;
  line-height: 1.5;
}

.progress-content {
  padding: 10px 0;
}

.jobs-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.job-item {
  padding: 12px;
  border: 1px solid var(--qc-border-subtle);
  border-radius: 8px;
  background: var(--qc-raised);
  cursor: pointer;
  transition: all 0.2s;
}

.job-item:hover {
  border-color: var(--qc-amber);
}

.job-item.active {
  border-color: var(--qc-amber);
  background: var(--qc-amber-dim);
}

.job-info {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.job-name {
  font-weight: 600;
  color: var(--qc-text);
}

.job-progress {
  margin-top: 8px;
}

.job-actions {
  margin-top: 8px;
  display: flex;
  justify-content: flex-end;
}

.step-item {
  margin-bottom: 15px;
}

.step-header {
  display: flex;
  justify-content: space-between;
  margin-bottom: 5px;
}

.step-name {
  font-weight: 500;
}

.step-status {
  color: #909399;
  font-size: 14px;
}

.error-alert {
  margin-top: 15px;
}

.result-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
  gap: 20px;
}

.result-item {
  background: var(--qc-surface);
  border: 1px solid var(--qc-border-subtle);
  border-radius: 8px;
  padding: 15px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.stem-header {
  display: flex;
  align-items: center;
  gap: 8px;
}

.stem-name {
  font-weight: 600;
  font-size: 14px;
  color: var(--qc-text);
}

.audio-player {
  width: 100%;
  height: 40px;
}

.download-btn {
  width: 100%;
}
</style>
