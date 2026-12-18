<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Download, Edit, Microphone, Upload, VideoPlay } from '@element-plus/icons-vue'
import AppHeader from '../components/AppHeader.vue'
import { authFetch, createVoiceCloneJob, createVoiceProfile, deleteVoiceProfile, errorMessage, fetchJob, fetchScriptProjects, fetchVoiceCloneStatus, fetchVoiceProfiles, updateVoiceProfile } from '../api'
import { usePolling } from '../composables/usePolling'

const router = useRouter()
const profiles = ref([])
const scriptProjects = ref([])
const selectedProjectId = ref('')
const selectedId = ref('')
const status = ref(null)
const creating = ref(false)
const profileCreationJob = ref(null)
const createDialogVisible = ref(false)
const generating = ref(false)
const profileName = ref('')
const referenceFile = ref(null)
const text = ref('')
const currentJob = ref(null)
const resultUrl = ref('')
const { start: startPolling, stopAll: stopPolling } = usePolling()
let stopJobPolling = null
let stopProfileCreationPolling = null

const selected = computed(() => profiles.value.find(item => item.id === selectedId.value) || null)
const statusLabel = computed(() => {
  if (!status.value?.engines) return '服务状态待确认'
  const ready = Object.values(status.value.engines).some(engine => engine?.available || engine?.loaded)
  return ready ? '语音引擎就绪' : '语音引擎按需加载'
})

async function loadProfiles() {
  if (!selectedProjectId.value) { profiles.value = []; selectedId.value = ''; return }
  profiles.value = await fetchVoiceProfiles(selectedProjectId.value)
  if (!selectedId.value && profiles.value.length) selectedId.value = profiles.value[0].id
}

async function initialize() {
  try {
    status.value = await fetchVoiceCloneStatus()
    scriptProjects.value = await fetchScriptProjects()
    if (scriptProjects.value.length) selectedProjectId.value = scriptProjects.value[0].id
    await loadProfiles()
  } catch (error) { ElMessage.error(errorMessage(error, '加载音色克隆模块失败')) }
}

function selectReference(file) {
  referenceFile.value = file.raw
  return false
}

async function addProfile() {
  if (!selectedProjectId.value || !profileName.value.trim() || !referenceFile.value) {
    ElMessage.warning('请填写音色名称并选择参考音频')
    return
  }
  creating.value = true
  try {
    const form = new FormData()
    form.append('project_id', String(selectedProjectId.value))
    form.append('character_name', profileName.value.trim())
    form.append('reference_audio', referenceFile.value)
    const task = await createVoiceProfile(form)
    profileCreationJob.value = { ...task, status: 'pending', progress: 0, steps: [] }
    profileName.value = ''
    referenceFile.value = null
    createDialogVisible.value = false
    ElMessage.success('已提交后台创建，识别完成后会自动加入音色库')
    pollProfileCreation(task.job_id)
  } catch (error) {
    ElMessage.error(errorMessage(error, '创建音色档案失败'))
  } finally { creating.value = false }
}

function pollProfileCreation(jobId) {
  stopProfileCreationPolling?.()
  stopProfileCreationPolling = startPolling(() => fetchJob(jobId), {
    intervalMs: 1500,
    onResult: async job => {
      profileCreationJob.value = job
      if (!['completed', 'failed', 'cancelled'].includes(job.status)) return
      if (job.status === 'completed') {
        try {
          await loadProfiles()
          const createdId = job.result?.profile?.id
          if (createdId && profiles.value.some(item => item.id === createdId)) selectedId.value = createdId
          ElMessage.success('音色已创建完成')
        } catch (error) {
          ElMessage.error(errorMessage(error, '音色已创建，但刷新音色库失败'))
        }
      } else {
        ElMessage.error(job.error || '音色创建失败')
      }
    },
    onError: error => {
      console.error('Profile creation polling error:', error)
      return true
    },
  })
}

function openCreateDialog() {
  // 所有登录用户均可创建音色（编辑/删除仍仅限管理员）
  createDialogVisible.value = true
}

async function editProfile() {
  if (!selected.value) return
  try {
    const { value: name } = await ElMessageBox.prompt('音色名称', '编辑音色档案', { inputValue: selected.value.name })
    const { value: referenceText } = await ElMessageBox.prompt('请校对参考音频文字稿（会影响克隆相似度）', '编辑文字稿', {
      inputValue: selected.value.reference_text, inputType: 'textarea', inputRows: 7,
    })
    const updated = await updateVoiceProfile(selected.value.id, { character_name: name, reference_text: referenceText })
    const index = profiles.value.findIndex(item => item.id === updated.id)
    profiles.value[index] = updated
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error, '保存失败'))
  }
}

async function removeProfile() {
  if (!selected.value) return
  ElMessageBox.confirm(`删除“${selected.value.name}”及其参考音频？`, '删除音色', { type: 'warning' })
    .then(async () => {
      try {
        await deleteVoiceProfile(selected.value.id)
        profiles.value = profiles.value.filter(item => item.id !== selected.value.id)
        selectedId.value = profiles.value[0]?.id || ''
        ElMessage.success('已删除')
      } catch (error) {
        ElMessage.error(errorMessage(error, '删除失败'))
      }
    })
    .catch(() => {})
}

async function generate() {
  if (!selected.value || !text.value.trim()) { ElMessage.warning('请选择音色并输入待朗读文本'); return }
  generating.value = true
  currentJob.value = null
  if (resultUrl.value) URL.revokeObjectURL(resultUrl.value)
  resultUrl.value = ''
  try {
    const data = await createVoiceCloneJob({
      profile_id: selected.value.id,
      text: text.value.trim(),
    })
    currentJob.value = { job_id: data.job_id, name: data.name, status: 'pending', steps: [] }
    poll(data.job_id)
  } catch (error) { generating.value = false; ElMessage.error(errorMessage(error, '提交生成任务失败')) }
}

function poll(jobId) {
  stopJobPolling?.()
  stopJobPolling = startPolling(() => fetchJob(jobId), {
    intervalMs: 2000,
    onResult: async job => {
      currentJob.value = job
      if (['completed', 'failed', 'cancelled'].includes(job.status)) {
        generating.value = false
        if (job.status === 'completed') {
          try {
            const response = await authFetch(`/api/voice-clone/jobs/${jobId}/audio`)
            resultUrl.value = URL.createObjectURL(await response.blob())
            ElMessage.success('克隆语音已生成')
          } catch (error) {
            ElMessage.error(errorMessage(error, '语音已生成，但读取输出文件失败'))
          }
        } else ElMessage.error(job.error || '生成失败')
      }
    },
    onError: (err) => {
      console.error('Polling error:', err)
      generating.value = false
      // 返回 true 让轮询继续：瞬时网络故障不应终止轮询并留下僵尸任务
      // （与 VocalSeparationPage 的 onError 语义一致）
      return true
    },
  })
}

async function download() {
  if (!currentJob.value?.job_id) return
  try {
    const response = await authFetch(`/api/voice-clone/jobs/${currentJob.value.job_id}/audio`)
    const url = URL.createObjectURL(await response.blob())
    const a = document.createElement('a'); a.href = url; a.download = `${currentJob.value.name}.wav`; a.click(); URL.revokeObjectURL(url)
  } catch (error) {
    ElMessage.error(errorMessage(error, '下载语音失败'))
  }
}

onMounted(initialize)
watch(selectedProjectId, () => { selectedId.value = ''; loadProfiles() })
onUnmounted(() => { stopPolling(); if (resultUrl.value) URL.revokeObjectURL(resultUrl.value) })
</script>

<template>
  <div class="page-shell">
    <AppHeader>
      <template #nav>
        <button class="back-btn" @click="router.push('/')">
          <span class="back-icon">←</span>
          <span>首页</span>
          <span class="crumb-sep">/</span>
          <span class="crumb-current">音色克隆</span>
        </button>
      </template>
    </AppHeader>
    <main class="voice-page">
    <header class="voice-header">
      <div>
        <div class="title-row"><h1>音色克隆</h1><span class="engine-status" :class="{ ready: status?.engines }"><i></i>{{ statusLabel }}</span></div>
        <p>创建、训练并应用专属音色模型，让角色声音保持一致</p>
      </div>
    </header>

    <section class="voice-workspace">
      <aside class="voice-library">
        <div class="field-label">当前剧本</div>
        <el-select v-model="selectedProjectId" filterable placeholder="选择已审核剧本" class="project-select">
          <el-option v-for="project in scriptProjects" :key="project.id" :label="project.title" :value="project.id" />
        </el-select>
        <div class="library-heading"><h2>我的音色库</h2><span>共 {{ profiles.length }} 个音色</span></div>
        <div v-if="!selectedProjectId" class="library-placeholder">请先选择一个已审核剧本</div>
        <el-empty v-else-if="!profiles.length" class="library-empty" description="暂无音色" :image-size="54" />
        <div v-else class="profile-list" aria-label="音色列表">
          <button v-for="profile in profiles" :key="profile.id" class="profile-card" :class="{ selected: profile.id === selectedId }" type="button" @click="selectedId = profile.id">
            <span class="profile-avatar">{{ profile.name?.slice(0, 1) || '音' }}</span>
            <span class="profile-copy"><b>{{ profile.name }}</b><small>专属音色 · 已录入参考音频</small></span>
            <span class="online-dot" aria-label="音色可用"></span>
          </button>
        </div>
        <el-button class="new-profile-button" plain :icon="Microphone" @click="openCreateDialog">创建新音色</el-button>
        <div v-if="profileCreationJob" class="profile-creation-job">
          <div class="profile-creation-heading"><b>后台创建音色</b><span>{{ profileCreationJob.status === 'completed' ? '已完成' : profileCreationJob.status === 'failed' || profileCreationJob.status === 'cancelled' ? '失败' : '处理中' }}</span></div>
          <el-progress :percentage="Math.round((profileCreationJob.progress || 0) * 100)" :status="profileCreationJob.status === 'failed' || profileCreationJob.status === 'cancelled' ? 'exception' : undefined" />
          <small v-if="profileCreationJob.error">{{ profileCreationJob.error }}</small>
          <small v-else>可以继续浏览页面，识别完成后自动刷新</small>
        </div>
        <p class="access-note">音色为团队共享资产，所有用户均可创建、编辑或删除。</p>
      </aside>

      <section class="generation-panel">
        <template v-if="selected">
          <div class="panel-heading">
            <div><h2>{{ selected.name }}</h2><p>音色模型 ID: <code>{{ selected.id }}</code></p></div>
            <div class="profile-actions">
              <el-button circle text :icon="Edit" aria-label="编辑音色" @click="editProfile" />
              <el-button circle text type="danger" :icon="Delete" aria-label="删除音色" @click="removeProfile" />
            </div>
          </div>
          <div class="reference-audio"><div class="reference-icon"><el-icon><Microphone /></el-icon></div><b>已录入参考音频</b><span>音色训练已完成，可直接生成语音</span></div>
          <label class="field-label" for="voice-text">生成台词</label>
          <el-input id="voice-text" v-model="text" class="voice-text" type="textarea" :rows="6" maxlength="3000" show-word-limit placeholder="输入至少 8 个字符的台词" />
          <div class="generation-settings">
            <div class="engine-readonly"><span class="field-label">音色引擎</span><div class="engine-pill"><b>Qwen3-TTS</b><small>本地模型 · 参考文字稿驱动</small></div></div>
          </div>
          <el-button class="generate-button" type="primary" size="large" :loading="generating" :disabled="!text.trim()" :icon="VideoPlay" @click="generate">提交并生成任务</el-button>
          <div v-if="currentJob" class="job"><b>{{ currentJob.name }}</b><el-progress :percentage="Math.round((currentJob.progress || 0) * 100)" :status="currentJob.status === 'failed' ? 'exception' : undefined" /><span>{{ currentJob.status === 'completed' ? '已完成' : currentJob.status === 'failed' ? currentJob.error : '处理中…' }}</span></div>
        </template>
        <el-empty v-else class="select-empty" description="从左侧选择一个音色后开始生成" :image-size="72" />
      </section>

      <aside class="output-panel">
        <template v-if="resultUrl"><div class="output-heading"><h2>生成结果</h2><span class="online-dot"></span></div><audio :src="resultUrl" controls/><el-button class="download-button" :icon="Download" @click="download">下载 WAV</el-button></template>
        <div v-else class="output-empty"><el-icon><VideoPlay /></el-icon><p>暂无生成数据。</p><span>生成的语音会显示在这里</span></div>
      </aside>
    </section>

    <el-dialog v-model="createDialogVisible" class="create-voice-dialog" width="560px" :show-close="true" destroy-on-close>
      <template #header><div class="dialog-title"><h2>创建新音色</h2><p>上传参考音频并填写角色信息，训练专属音色模型</p></div></template>
      <div class="dialog-form">
        <label class="field-label" for="profile-name">角色名称</label>
        <el-input id="profile-name" v-model="profileName" maxlength="80" show-word-limit placeholder="请输入角色名称，例如：王大仙" />
        <label class="field-label">参考音频</label>
        <el-upload class="reference-uploader" drag accept="audio/wav,audio/mpeg,audio/mp4,audio/flac,audio/ogg" :auto-upload="false" :show-file-list="true" :limit="1" :on-change="selectReference">
          <el-icon class="upload-icon"><Upload /></el-icon><strong>点击上传或拖拽音频文件到此处</strong><span>支持 WAV / MP3 / M4A / FLAC / OGG，大小不超过 200MB</span><el-button plain type="primary">选择文件</el-button>
        </el-upload>
        <p class="upload-help">建议上传 10 秒以上的清晰单人干声，克隆效果更佳。</p>
      </div>
      <template #footer><el-button @click="createDialogVisible = false">取消</el-button><el-button type="primary" :loading="creating" @click="addProfile">提交并后台创建</el-button></template>
    </el-dialog>
    </main>
  </div>
</template>

<style scoped>
.page-shell {
  min-height: 100vh;
  background: var(--qc-base, #f5f7fa);
  display: flex;
  flex-direction: column;
}
.voice-page {
  width: 100%;
  max-width: var(--layout-wide, 1280px);
  margin: 0 auto;
  box-sizing: border-box;
  padding: var(--section-gap, 24px) var(--space-3, 24px) var(--space-4, 32px);
  color: var(--qc-text, #1f2937);
}
.voice-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 24px;
}
.title-row {
  display: flex;
  align-items: center;
  gap: 14px;
}
.title-row h1 {
  margin: 0;
  font-size: var(--text-page, 20px);
  font-weight: var(--weight-page, 600);
  letter-spacing: -0.3px;
  color: var(--qc-text, #1f2937);
}
.voice-header p {
  margin: 6px 0 0;
  color: var(--qc-text-dim, #6b7280);
  font-size: var(--text-body, 14px);
}
.engine-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--qc-text-muted, #8b95a5);
  font-size: 12px;
}
.engine-status i,
.online-dot {
  width: 8px;
  height: 8px;
  display: inline-block;
  border-radius: 50%;
  background: var(--qc-text-muted, #8b95a5);
}
.engine-status.ready i,
.online-dot {
  background: var(--qc-green, #52c41a);
  box-shadow: 0 0 10px var(--qc-green-dim, rgba(82, 196, 26, 0.2));
}
.voice-workspace {
  display: grid;
  grid-template-columns: minmax(235px, 0.82fr) minmax(420px, 1.5fr) minmax(230px, 0.72fr);
  min-height: 610px;
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
  border-radius: var(--qc-card-radius, 12px);
  overflow: hidden;
  background: var(--qc-surface, #fff);
  box-shadow: var(--qc-shadow-sm, 0 1px 3px rgba(0, 0, 0, 0.1));
}
.voice-library,
.generation-panel,
.output-panel {
  min-width: 0;
  padding: 22px;
}
.voice-library,
.generation-panel {
  border-right: 1px solid var(--qc-border-subtle, #e5e7eb);
}
.voice-library {
  display: flex;
  flex-direction: column;
  background: var(--qc-raised, #f5f7fa);
}
.field-label {
  display: block;
  margin: 0 0 8px;
  color: var(--qc-text-dim, #6b7280);
  font-size: 13px;
  font-weight: 500;
}
.project-select {
  width: 100%;
}
.library-heading {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin: 26px 0 14px;
}
.library-heading h2,
.panel-heading h2,
.output-heading h2 {
  margin: 0;
  color: var(--qc-text, #1f2937);
  font-size: 16px;
  font-weight: 600;
}
.library-heading span {
  color: var(--qc-text-muted, #8b95a5);
  font-size: 12px;
}
.profile-list {
  display: grid;
  gap: 8px;
  overflow: auto;
  max-height: 385px;
  padding: 2px;
}
.profile-card {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 11px;
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
  border-radius: 8px;
  padding: 10px;
  color: var(--qc-text, #1f2937);
  background: var(--qc-surface, #fff);
  text-align: left;
  cursor: pointer;
  transition: all 0.2s ease;
}
.profile-card:hover {
  border-color: var(--qc-amber, #2a6eb4);
  background: var(--qc-primary-soft, rgba(42, 110, 180, 0.12));
}
.profile-card.selected {
  border-color: var(--qc-amber, #2a6eb4);
  background: var(--qc-primary-soft, rgba(42, 110, 180, 0.12));
  box-shadow: inset 3px 0 0 var(--qc-amber, #2a6eb4);
}
.profile-card:focus-visible {
  outline: 2px solid var(--qc-amber, #2a6eb4);
  outline-offset: 2px;
}
.profile-avatar {
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--qc-primary-soft, rgba(42, 110, 180, 0.12));
  color: var(--qc-amber, #2a6eb4);
  font-size: 16px;
  font-weight: 600;
}
.profile-copy {
  min-width: 0;
  display: grid;
  gap: 3px;
}
.profile-copy b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
  color: var(--qc-text, #1f2937);
}
.profile-copy small {
  overflow: hidden;
  color: var(--qc-text-muted, #8b95a5);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.profile-card .online-dot {
  margin-left: auto;
  flex: 0 0 auto;
}
.new-profile-button {
  width: 100%;
  min-height: 40px;
  margin-top: auto;
}
.generation-panel {
  display: flex;
  flex-direction: column;
  background: var(--qc-surface, #fff);
}
.panel-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 22px;
}
.panel-heading p {
  margin: 8px 0 0;
  color: var(--qc-text-muted, #8b95a5);
  font-size: 12px;
}
.panel-heading code {
  color: var(--qc-text-dim, #6b7280);
  word-break: break-all;
  background: var(--qc-raised, #f5f7fa);
  padding: 2px 6px;
  border-radius: 4px;
}
.profile-actions {
  display: flex;
}
.reference-audio {
  min-height: 126px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 7px;
  border: 1px dashed var(--qc-border-subtle, #e5e7eb);
  border-radius: var(--qc-card-radius, 12px);
  color: var(--qc-text, #1f2937);
  background: var(--qc-raised, #f5f7fa);
  margin-bottom: 20px;
}
.reference-audio b {
  font-size: 15px;
}
.reference-audio span {
  color: var(--qc-text-muted, #8b95a5);
  font-size: 12px;
}
.reference-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border-radius: 50%;
  color: var(--qc-amber, #2a6eb4);
  background: var(--qc-primary-soft, rgba(42, 110, 180, 0.12));
  font-size: 22px;
}
.voice-text {
  width: 100%;
}
.generation-settings {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin: 16px 0;
}
.generation-settings :deep(.el-select) {
  width: 100%;
}
.engine-readonly {
  grid-column: 1 / -1;
}
.engine-pill {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
  border-radius: 8px;
  color: var(--qc-text, #1f2937);
  background: var(--qc-raised, #f5f7fa);
}
.engine-pill b {
  color: var(--qc-text, #1f2937);
}
.engine-pill small {
  color: var(--qc-text-muted, #8b95a5);
  font-size: 12px;
}
.generate-button {
  width: 100%;
  min-height: 44px;
  margin-top: auto;
}
.job {
  display: grid;
  gap: 8px;
  margin-top: 16px;
  padding: 12px;
  border-radius: 8px;
  color: var(--qc-text-dim, #6b7280);
  font-size: 12px;
  background: var(--qc-raised, #f5f7fa);
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
}
.select-empty {
  margin: auto;
}
.output-panel {
  display: flex;
  flex-direction: column;
  background: var(--qc-raised, #f5f7fa);
}
.output-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.output-panel audio {
  width: 100%;
}
.download-button {
  margin-top: 12px;
  width: 100%;
}
.output-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 260px;
  text-align: center;
  color: var(--qc-text-muted, #8b95a5);
}
.output-empty .el-icon {
  font-size: 55px;
  opacity: 0.25;
}
.output-empty p {
  margin: 14px 0 5px;
  color: var(--qc-text-dim, #6b7280);
  font-size: 14px;
}
.output-empty span {
  font-size: 12px;
}
.dialog-title h2 {
  margin: 0;
  color: var(--qc-text, #1f2937);
  font-size: 20px;
}
.dialog-title p {
  margin: 7px 0 0;
  color: var(--qc-text-dim, #6b7280);
  font-size: 13px;
}
.dialog-form {
  display: grid;
  gap: 10px;
}
.dialog-form .field-label:not(:first-child) {
  margin-top: 12px;
}
.reference-uploader {
  width: 100%;
}
.reference-uploader :deep(.el-upload),
.reference-uploader :deep(.el-upload-dragger) {
  width: 100%;
}
.reference-uploader :deep(.el-upload-dragger) {
  min-height: 176px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 9px;
}
.reference-uploader strong {
  color: var(--qc-text, #1f2937);
  font-size: 14px;
}
.reference-uploader span {
  color: var(--qc-text-muted, #8b95a5);
  font-size: 12px;
}
.upload-icon {
  color: var(--qc-amber, #2a6eb4);
  font-size: 34px;
}
.upload-help {
  display: flex;
  align-items: center;
  gap: 5px;
  margin: 4px 0 0;
  color: var(--qc-text-muted, #8b95a5);
  font-size: 12px;
}
.upload-help::before {
  content: 'i';
  display: grid;
  place-items: center;
  width: 14px;
  height: 14px;
  border: 1px solid currentColor;
  border-radius: 50%;
  font-size: 10px;
  font-weight: 700;
}
.profile-creation-job {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding: 11px 12px;
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
  border-radius: 8px;
  color: var(--qc-text-dim, #6b7280);
  background: var(--qc-raised, #f5f7fa);
  font-size: 12px;
}
.profile-creation-heading {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.profile-creation-heading b {
  color: var(--qc-text, #1f2937);
}
.profile-creation-heading span,
.profile-creation-job small {
  color: var(--qc-text-muted, #8b95a5);
}
.profile-creation-job small {
  line-height: 1.45;
}
.access-note {
  margin: 12px 0 0;
  font-size: 12px;
  color: var(--qc-text-muted, #8b95a5);
}
.library-placeholder {
  padding: 24px 12px;
  text-align: center;
  color: var(--qc-text-muted, #8b95a5);
  font-size: 13px;
  border: 1px dashed var(--qc-border-subtle, #e5e7eb);
  border-radius: 8px;
}
@media (max-width: 1060px) {
  .voice-workspace {
    grid-template-columns: 280px minmax(0, 1fr);
  }
  .output-panel {
    grid-column: 1 / -1;
    min-height: 150px;
    border-top: 1px solid var(--qc-border-subtle, #e5e7eb);
  }
  .output-empty {
    min-height: 100px;
  }
  .voice-library {
    border-right: 1px solid var(--qc-border-subtle, #e5e7eb);
  }
  .generation-panel {
    border-right: 0;
  }
}
@media (max-width: 720px) {
  .voice-page {
    padding: 16px 14px 28px;
  }
  .voice-header {
    margin-bottom: 18px;
    flex-direction: column;
  }
  .title-row {
    flex-wrap: wrap;
    gap: 8px;
  }
  .title-row h1 {
    font-size: 18px;
  }
  .voice-header p {
    font-size: 13px;
  }
  .voice-workspace {
    grid-template-columns: 1fr;
    border-radius: 12px;
  }
  .voice-library,
  .generation-panel {
    border-right: 0;
    border-bottom: 1px solid var(--qc-border-subtle, #e5e7eb);
  }
  .voice-library {
    min-height: 370px;
  }
  .profile-list {
    max-height: 240px;
  }
  .generation-settings {
    grid-template-columns: 1fr;
  }
  .output-panel {
    grid-column: auto;
  }
  .create-voice-dialog {
    width: calc(100% - 28px) !important;
  }
}
@media (prefers-reduced-motion: reduce) {
  .profile-card {
    transition: none;
  }
}
</style>