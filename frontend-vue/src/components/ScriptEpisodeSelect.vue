<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage, fetchScriptEpisode, fetchScriptEpisodes, fetchScriptProjects } from '../api'

const props = defineProps({
  label: { type: String, default: '剧本库' },
})
const emit = defineEmits(['select', 'clear'])

const loading = ref(false)
const projects = ref([])
const episodes = ref([])
const projectId = ref('')
const episodeId = ref('')

onMounted(loadProjects)

async function loadProjects() {
  loading.value = true
  try {
    projects.value = await fetchScriptProjects()
  } catch (err) {
    ElMessage.error(errorMessage(err, '加载剧本库失败'))
  } finally {
    loading.value = false
  }
}

async function onProjectChange(value) {
  episodeId.value = ''
  episodes.value = []
  emit('clear')
  if (!value) return
  try {
    const data = await fetchScriptEpisodes(value)
    episodes.value = data.episodes || []
  } catch (err) {
    ElMessage.error(errorMessage(err, '加载分集失败'))
  }
}

async function onEpisodeChange(value) {
  if (!value) {
    emit('clear')
    return
  }
  try {
    const data = await fetchScriptEpisode(value)
    emit('select', {
      ...(data.episode || {}),
      project: data.project || null,
    })
  } catch (err) {
    ElMessage.error(errorMessage(err, '读取分集失败'))
  }
}

function clearSelection() {
  projectId.value = ''
  episodeId.value = ''
  episodes.value = []
  emit('clear')
}
</script>

<template>
  <div class="script-select">
    <div class="select-head">
      <span>{{ props.label }}</span>
      <button type="button" class="tiny-btn" @click="loadProjects">刷新</button>
    </div>
    <div class="select-grid">
      <el-select
        v-model="projectId"
        :loading="loading"
        clearable
        filterable
        placeholder="选择剧本"
        @change="onProjectChange"
      >
        <el-option
          v-for="project in projects"
          :key="project.id"
          :label="`${project.title}（${project.episode_count}集）`"
          :value="project.id"
        />
      </el-select>
      <el-select
        v-model="episodeId"
        clearable
        filterable
        :disabled="!projectId"
        placeholder="选择集数"
        @change="onEpisodeChange"
      >
        <el-option
          v-for="episode in episodes"
          :key="episode.id"
          :label="episode.title"
          :value="episode.id"
        />
      </el-select>
    </div>
    <button v-if="projectId || episodeId" type="button" class="clear-btn" @click="clearSelection">清除选择</button>
  </div>
</template>

<style scoped>
.script-select { display: grid; gap: 8px; }
.select-head { display: flex; justify-content: space-between; align-items: center; }
.select-head span {
  font-size: 11px; font-weight: 700; color: var(--qc-text-muted);
  text-transform: uppercase; letter-spacing: 0.3px;
}
.select-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(110px, 0.7fr); gap: 8px; }
.tiny-btn, .clear-btn {
  border: 1px solid var(--qc-border-subtle); border-radius: 4px;
  background: transparent; color: var(--qc-text-muted); cursor: pointer;
  transition: all 0.15s;
}
.tiny-btn:hover, .clear-btn:hover { border-color: var(--qc-amber); color: var(--qc-amber); }
@media (max-width: 520px) {
  .select-grid { grid-template-columns: 1fr; }
}
</style>
