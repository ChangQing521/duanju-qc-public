<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { errorMessage, deleteScriptProject, fetchScriptEpisode, fetchScriptEpisodes, fetchScriptProjects, updateScriptDisplayMode } from '../api'
import AppHeader from '../components/AppHeader.vue'

const router = useRouter()
const fileInput = ref(null)
const uploading = ref(false)
const projects = ref([])
const episodes = ref([])
const selectedProject = ref(null)
const selectedEpisode = ref(null)
const previewText = ref('')
const error = ref('')

onMounted(loadProjects)

async function loadProjects(preferredProjectId = selectedProject.value?.id) {
  try {
    projects.value = await fetchScriptProjects()
    const nextProject = projects.value.find(project => project.id === preferredProjectId) || projects.value[0]
    if (nextProject) {
      await selectProject(nextProject)
    } else {
      selectedProject.value = null
      selectedEpisode.value = null
      episodes.value = []
      previewText.value = ''
    }
  } catch (err) {
    error.value = errorMessage(err, '加载剧本库失败')
  }
}

async function selectProject(project) {
  selectedProject.value = project
  selectedEpisode.value = null
  previewText.value = ''
  try {
    const data = await fetchScriptEpisodes(project.id)
    episodes.value = data.episodes || []
    if (episodes.value.length) {
      await selectEpisode(episodes.value[0])
    }
  } catch (err) {
    error.value = errorMessage(err, '加载分集失败')
  }
}

async function selectEpisode(episode) {
  selectedEpisode.value = episode
  try {
    const data = await fetchScriptEpisode(episode.id)
    previewText.value = data.episode?.content || ''
  } catch (err) {
    error.value = errorMessage(err, '加载分集内容失败')
  }
}

async function handleUpload(event) {
  const file = event.target.files?.[0]
  if (!file) return
  uploading.value = true
  try {
    const formData = new FormData()
    formData.append('file', file)
    const { authFetch } = await import('../api')
    const response = await authFetch('/api/split-script', { method: 'POST', body: formData })
    const result = await response.json()
    ElMessage.success(`剧本拆分成功，识别到 ${result.total || result.project?.episode_count || 0} 集`)
    await loadProjects(result.project?.id)
  } catch (err) {
    ElMessage.error(errorMessage(err, '上传失败'))
  } finally {
    uploading.value = false
    event.target.value = ''
  }
}

async function deleteProject(project) {
  try {
    await ElMessageBox.confirm(`确定删除「${project.title}」？`, '删除剧本', { type: 'warning' })
    await deleteScriptProject(project.id)
    ElMessage.success('已删除')
    selectedProject.value = null
    await loadProjects()
  } catch (err) {
    if (err !== 'cancel') {
      ElMessage.error(errorMessage(err, '删除失败'))
    }
  }
}

async function toggleDisplayMode(project) {
  const newMode = project.display_mode === 'portrait' ? 'landscape' : 'portrait'
  const modeLabel = newMode === 'portrait' ? '竖屏（每行 9 字）' : '横屏（每行 12 字）'
  try {
    await ElMessageBox.confirm(
      `确定将「${project.title}」切换为${modeLabel}？`,
      '切换显示模式',
      { type: 'info', confirmButtonText: '切换', cancelButtonText: '取消' }
    )
    await updateScriptDisplayMode(project.id, newMode)
    ElMessage.success(`已切换为${modeLabel}`)
    await loadProjects()
  } catch (err) {
    if (err !== 'cancel') {
      ElMessage.error(errorMessage(err, '切换失败'))
    }
  }
}
</script>

<template>
  <div class="page-shell">
    <AppHeader>
      <template #nav>
        <button class="back-btn" @click="router.push('/')">
          <span class="back-icon">←</span>
          <span>首页</span>
          <span class="crumb-sep">/</span>
          <span class="crumb-current">剧本拆分</span>
        </button>
      </template>
    </AppHeader>
    <main class="page-content">
      <div class="page-header">
        <h1>剧本拆分</h1>
        <p class="subtitle">上传剧本文档，自动按集拆分并管理</p>
      </div>

      <el-row :gutter="20">
        <el-col :span="8">
          <el-card class="project-card">
            <template #header>
              <div class="card-header">
                <span>剧本库</span>
                <el-button type="primary" size="small" :loading="uploading" @click="fileInput?.click()">上传剧本</el-button>
              </div>
            </template>
            <input ref="fileInput" type="file" accept=".docx,.docm,.pdf,.txt" style="display:none" @change="handleUpload" />
            <div v-if="projects.length" class="project-list">
              <div
                v-for="p in projects"
                :key="p.id"
                :class="['project-item', { active: selectedProject?.id === p.id }]"
                @click="selectProject(p)"
              >
                <div class="project-title">{{ p.title }}</div>
                <div class="project-meta">
                  <span>{{ p.episode_count }} 集</span>
                  <el-tag size="small" :type="p.status === 'approved' ? 'success' : p.status === 'rejected' ? 'danger' : 'warning'">
                    {{ p.status === 'approved' ? '已审核' : p.status === 'rejected' ? '未通过' : '待审核' }}
                  </el-tag>
                </div>
              </div>
            </div>
            <el-empty v-else description="暂无剧本" />
          </el-card>
        </el-col>

        <el-col :span="16">
          <el-card v-if="selectedProject" class="detail-card">
            <template #header>
              <div class="card-header">
                <span>{{ selectedProject.title }}</span>
                <div>
                  <el-button size="small" @click="toggleDisplayMode(selectedProject)">
                    {{ selectedProject.display_mode === 'landscape' ? '横屏 12 字' : '竖屏 9 字' }}
                  </el-button>
                  <el-button size="small" type="danger" @click="deleteProject(selectedProject)">删除</el-button>
                  <el-button size="small" type="primary" @click="router.push('/subtitle')">AI 校对</el-button>
                </div>
              </div>
            </template>

            <div class="episodes-grid">
              <div
                v-for="ep in episodes"
                :key="ep.id"
                :class="['episode-item', { active: selectedEpisode?.id === ep.id }]"
                @click="selectEpisode(ep)"
              >
                <div class="episode-title">{{ ep.title || '第' + ep.index + '集' }}</div>
                <div class="episode-meta">{{ ep.char_count }} 字</div>
              </div>
            </div>

            <div v-if="selectedEpisode" class="preview-panel">
              <h3>{{ selectedEpisode.title || '第' + selectedEpisode.index + '集' }} 预览</h3>
              <pre class="preview-text">{{ previewText }}</pre>
            </div>
          </el-card>
          <el-empty v-else description="选择左侧剧本查看详情" />
        </el-col>
      </el-row>
    </main>
  </div>
</template>

<style scoped>
.page-shell { min-height: 100vh; }
.page-content { max-width: 1200px; margin: 0 auto; padding: 24px; }
.page-header { margin-bottom: 24px; }
.page-header h1 { font-size: 20px; font-weight: 600; margin: 0 0 8px; }
.subtitle { color: var(--el-text-color-secondary); margin: 0; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.project-list { display: flex; flex-direction: column; gap: 8px; }
.project-item { padding: 12px; border-radius: 8px; cursor: pointer; border: 1px solid var(--el-border-color-lighter); transition: all 0.2s; }
.project-item:hover { border-color: var(--el-color-primary); }
.project-item.active { border-color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.project-title { font-weight: 500; margin-bottom: 4px; }
.project-meta { display: flex; gap: 8px; align-items: center; font-size: 12px; color: var(--el-text-color-secondary); }
.episodes-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 8px; margin-bottom: 16px; }
.episode-item { padding: 10px; border-radius: 8px; cursor: pointer; border: 1px solid var(--el-border-color-lighter); text-align: center; transition: all 0.2s; }
.episode-item:hover { border-color: var(--el-color-primary); }
.episode-item.active { border-color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.episode-title { font-weight: 500; font-size: 13px; }
.episode-meta { font-size: 11px; color: var(--el-text-color-secondary); margin-top: 2px; }
.preview-panel { margin-top: 16px; }
.preview-panel h3 { margin: 0 0 8px; font-size: 14px; }
.preview-text { max-height: 400px; overflow: auto; padding: 12px; background: var(--el-fill-color-light); border-radius: 8px; font-size: 13px; line-height: 1.6; white-space: pre-wrap; }
</style>
