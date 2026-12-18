<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  approveScriptProject,
  errorMessage,
  fetchPendingScripts,
  fetchScriptEpisode,
  fetchScriptEpisodes,
  rejectScriptProject,
} from '../../api'

const emit = defineEmits(['count-change'])

const loading = ref(false)
const projects = ref([])
const selectedProject = ref(null)
const episodes = ref([])
const selectedEpisodeId = ref(null)
const episodeContent = ref('')
const reviewVisible = ref(false)
const detailLoading = ref(false)
const actionLoading = ref(false)

onMounted(loadPending)

async function loadPending() {
  loading.value = true
  try {
    const data = await fetchPendingScripts()
    projects.value = data.projects || []
    emit('count-change', data.count ?? projects.value.length)
  } catch (err) {
    ElMessage.error(errorMessage(err, '加载待审核剧本失败'))
  } finally {
    loading.value = false
  }
}

async function openReview(project) {
  selectedProject.value = project
  episodes.value = []
  selectedEpisodeId.value = null
  episodeContent.value = ''
  reviewVisible.value = true
  detailLoading.value = true
  try {
    const data = await fetchScriptEpisodes(project.id)
    episodes.value = data.episodes || []
    if (episodes.value.length) {
      await selectEpisode(episodes.value[0].id)
    }
  } catch (err) {
    ElMessage.error(errorMessage(err, '读取剧本分集失败'))
  } finally {
    detailLoading.value = false
  }
}

async function selectEpisode(episodeId) {
  selectedEpisodeId.value = episodeId
  episodeContent.value = ''
  if (!episodeId) return
  try {
    const data = await fetchScriptEpisode(episodeId)
    episodeContent.value = data.episode?.content || ''
  } catch (err) {
    ElMessage.error(errorMessage(err, '读取分集内容失败'))
  }
}

async function decide(project, decision) {
  const approving = decision === 'approved'
  try {
    await ElMessageBox.confirm(
      `确认${approving ? '通过' : '驳回'}「${project.title}」吗？`,
      '剧本审核',
      {
        type: approving ? 'info' : 'warning',
        confirmButtonText: approving ? '通过审核' : '驳回剧本',
        cancelButtonText: '再检查一下',
      },
    )
  } catch (reason) {
    if (reason === 'cancel' || reason === 'close') return
    ElMessage.error(errorMessage(reason, '无法确认审核操作'))
    return
  }

  actionLoading.value = true
  try {
    if (approving) {
      await approveScriptProject(project.id)
    } else {
      await rejectScriptProject(project.id)
    }
    ElMessage.success(approving ? '剧本已通过审核' : '剧本已驳回')
    reviewVisible.value = false
    selectedProject.value = null
    await loadPending()
  } catch (err) {
    ElMessage.error(errorMessage(err, '审核操作失败'))
  } finally {
    actionLoading.value = false
  }
}

function formatTime(timestamp) {
  if (!timestamp) return '—'
  return new Date(timestamp * 1000).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit',
  })
}
</script>

<template>
  <section class="admin-section script-review-section">
    <div class="section-heading">
      <div>
        <h2>剧本审核 <span v-if="projects.length" class="pending-count">{{ projects.length }}</span></h2>
        <p>查看用户上传的拆分结果，确认集数和内容后再通过或驳回。</p>
      </div>
      <el-button :loading="loading" @click="loadPending">刷新</el-button>
    </div>

    <div v-loading="loading" class="review-list">
      <el-empty v-if="!projects.length" description="当前没有待审核剧本" />
      <article v-for="project in projects" :key="project.id" class="review-card">
        <div class="review-main">
          <div class="review-title-row">
            <h3>{{ project.title }}</h3>
            <el-tag type="warning" size="small">待审核</el-tag>
          </div>
          <p class="review-source">{{ project.source_name || '未记录文件名' }}</p>
          <div class="review-meta">
            <span>上传者：{{ project.created_by || '—' }}</span>
            <span>{{ project.episode_count }} 集</span>
            <span>{{ project.total_chars || 0 }} 字</span>
            <time>{{ formatTime(project.created_at) }}</time>
          </div>
        </div>
        <el-button type="primary" @click="openReview(project)">查看并审核</el-button>
      </article>
    </div>
  </section>

  <el-dialog
    v-model="reviewVisible"
    :title="selectedProject ? `审核剧本：${selectedProject.title}` : '审核剧本'"
    width="min(900px, calc(100vw - 32px))"
    top="6vh"
    destroy-on-close
  >
    <template v-if="selectedProject">
      <div class="dialog-meta">
        <span>{{ selectedProject.source_name || '未记录文件名' }}</span>
        <span>上传者：{{ selectedProject.created_by || '—' }}</span>
        <span>{{ selectedProject.episode_count }} 集 · {{ selectedProject.total_chars || 0 }} 字</span>
      </div>

      <div v-loading="detailLoading" class="episode-review">
        <el-empty v-if="!episodes.length && !detailLoading" description="没有可审核的分集，请驳回或检查上传文件" />
        <template v-else-if="episodes.length">
          <div class="episode-picker">
            <label for="script-review-episode">查看分集</label>
            <el-select
              id="script-review-episode"
              :model-value="selectedEpisodeId"
              filterable
              @change="selectEpisode"
            >
              <el-option
                v-for="episode in episodes"
                :key="episode.id"
                :label="episode.title || `第${episode.episode_no}集`"
                :value="episode.id"
              />
            </el-select>
          </div>
          <pre class="episode-preview">{{ episodeContent || '本集没有提取到正文内容。' }}</pre>
        </template>
      </div>
    </template>

    <template #footer>
      <div class="review-actions">
        <el-button @click="reviewVisible = false">关闭</el-button>
        <el-button
          type="danger"
          plain
          :disabled="!selectedProject"
          :loading="actionLoading"
          @click="decide(selectedProject, 'rejected')"
        >
          驳回剧本
        </el-button>
        <el-button
          type="primary"
          :disabled="!episodes.length"
          :loading="actionLoading"
          @click="decide(selectedProject, 'approved')"
        >
          通过审核
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.section-heading,
.review-card,
.review-title-row,
.review-meta,
.dialog-meta,
.review-actions {
  display: flex;
  align-items: center;
}
.section-heading { justify-content: space-between; gap: 16px; }
.section-heading h2 { margin-bottom: 4px; }
.section-heading p { margin: 0 0 14px; color: var(--text-muted); font-size: 13px; }
.pending-count { margin-left: 6px; color: var(--primary); font-size: 12px; }
.review-list { display: grid; gap: 10px; min-height: 72px; }
.review-card {
  justify-content: space-between;
  gap: 16px;
  padding: 16px;
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  background: var(--card-bg);
}
.review-main { min-width: 0; }
.review-title-row { gap: 10px; }
.review-title-row h3 { overflow: hidden; margin: 0; color: var(--text); font-size: 15px; text-overflow: ellipsis; white-space: nowrap; }
.review-source { margin: 6px 0 8px; color: var(--text-muted); font-size: 12px; overflow-wrap: anywhere; }
.review-meta { flex-wrap: wrap; gap: 8px 16px; color: var(--text-secondary); font-size: 12px; }
.review-meta time { color: var(--text-muted); }
.dialog-meta { flex-wrap: wrap; gap: 8px 18px; margin: -4px 0 16px; color: var(--text-secondary); font-size: 12px; }
.episode-review { min-height: 190px; }
.episode-picker { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.episode-picker label { flex: 0 0 auto; color: var(--text-secondary); font-size: 13px; }
.episode-picker .el-select { min-width: min(320px, 100%); }
.episode-preview {
  max-height: min(52vh, 560px);
  overflow: auto;
  margin: 0;
  padding: 16px;
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  background: var(--bg-subtle);
  color: var(--text);
  font-family: inherit;
  font-size: 13px;
  line-height: 1.75;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.review-actions { justify-content: flex-end; gap: 8px; }
@media (max-width: 600px) {
  .section-heading { align-items: flex-start; }
  .review-card { align-items: flex-start; flex-direction: column; }
  .review-card > .el-button { align-self: flex-start; }
  .episode-picker { align-items: flex-start; flex-direction: column; gap: 6px; }
  .episode-picker .el-select { width: 100%; }
  .review-actions { flex-wrap: wrap; }
}
</style>
