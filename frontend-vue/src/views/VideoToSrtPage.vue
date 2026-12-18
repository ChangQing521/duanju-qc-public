<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useJobsStore } from '../stores/jobs'
import { useSettingsStore } from '../stores/settings'
import { authFetch, errorMessage } from '../api'
import AppHeader from '../components/AppHeader.vue'
import JobList from '../components/JobList.vue'
import JobDetail from '../components/JobDetail.vue'
import ScriptEpisodeSelect from '../components/ScriptEpisodeSelect.vue'
import { ElMessage } from 'element-plus'

const router = useRouter()
const jobsStore = useJobsStore()
const settingsStore = useSettingsStore()

const fileInput = ref(null)
const fileNames = ref([])
const files = ref([])
const scriptText = ref('')
const scriptFile = ref(null)
const selectedScriptLabel = ref('')
const useAi = ref(true)
const submitting = ref(false)
const maxChars = ref(9)

// 热词
const hotwords = ref([])
const hotwordInput = ref('')
const extractingHotwords = ref(false)

onMounted(() => {
  jobsStore.loadJobs()
  settingsStore.loadDeepSeek()
  settingsStore.loadRewriteRules()
})

function onFileSelect(e) {
  const newFiles = [...e.target.files]
  if (!newFiles.length) return
  for (const f of newFiles) {
    if (!files.value.find(x => x.name === f.name && x.size === f.size)) {
      files.value.push(f)
      fileNames.value.push(f.name)
    }
  }
  fileInput.value.value = ''
}

function removeFile(idx) {
  files.value.splice(idx, 1)
  fileNames.value.splice(idx, 1)
}

function clearFiles() {
  files.value = []
  fileNames.value = []
}

async function onScriptFileChange(e) {
  const f = e.target.files[0]
  if (!f) return
  scriptFile.value = f
  try {
    scriptText.value = await f.text()
    // 自动提取热词
    if (scriptText.value.trim()) {
      await extractHotwords()
    }
  } catch {}
}

function onScriptDrop(e) {
  e.preventDefault()
  const f = e.dataTransfer.files[0]
  if (f) {
    scriptFile.value = f
    f.text().then(async t => {
      scriptText.value = t
      // 自动提取热词
      if (t.trim()) {
        await extractHotwords()
      }
    })
  }
}

async function onScriptSelected(episode) {
  scriptText.value = episode.content || ''
  selectedScriptLabel.value = `${episode.project?.title || '剧本'} / ${episode.title}`
  if (scriptText.value.trim()) {
    await extractHotwords()
  }
}

function clearSelectedScript() {
  selectedScriptLabel.value = ''
}

// ── 热词管理 ──
function addHotword() {
  const word = hotwordInput.value.trim()
  if (!word) return
  if (!hotwords.value.includes(word)) {
    hotwords.value.push(word)
  }
  hotwordInput.value = ''
}

function addHotwordOnEnter(e) {
  if (e.key === 'Enter') {
    e.preventDefault()
    addHotword()
  }
}

function removeHotword(idx) {
  hotwords.value.splice(idx, 1)
}

async function extractHotwords() {
  if (!scriptText.value.trim()) {
    ElMessage.warning('请先粘贴或上传剧本')
    return
  }
  extractingHotwords.value = true
  try {
    const resp = await authFetch('/api/extract-hotwords', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ script_text: scriptText.value.trim() }),
    })
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({ detail: '请求失败' }))
      throw new Error(err.detail || `HTTP ${resp.status}`)
    }
    const data = await resp.json()
    const newWords = (data.hotwords || []).filter(w => !hotwords.value.includes(w))
    if (newWords.length) {
      hotwords.value.push(...newWords)
      ElMessage.success(`提取到 ${newWords.length} 个热词`)
    } else {
      ElMessage.info('未发现新的热词')
    }
  } catch (e) {
    ElMessage.error(errorMessage(e, '提取热词失败'))
  } finally {
    extractingHotwords.value = false
  }
}

async function handleSubmit() {
  if (!files.value.length) { ElMessage.warning('请先选择视频文件'); return }
  if (useAi.value && !scriptText.value.trim()) { ElMessage.warning('请粘贴剧本后再启用 AI 校对'); return }
  if (useAi.value && !settingsStore.deepseek.configured) { ElMessage.warning('请先在后台管理中配置 AI API Key'); return }

  submitting.value = true
  let done = 0, failed = 0

  for (const f of files.value) {
    const fd = new FormData()
    fd.append('video', f)
    fd.append('use_ai', useAi.value)
    fd.append('script_text', scriptText.value.trim())
    fd.append('hotwords', hotwords.value.join(' '))
    fd.append('max_chars', maxChars.value)

    try {
      const resp = await authFetch('/api/video-to-srt', { method: 'POST', body: fd })
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: '请求失败' }))
        throw new Error(err.detail || `HTTP ${resp.status}`)
      }
      const data = await resp.json()
      jobsStore.upsertJob({
        job_id: data.job_id,
        name: data.name,
        type: 'asr',
        status: 'pending',
        progress: 0,
        eta_seconds: null,
        steps: [],
        result: null,
        error: null,
      })
      jobsStore.selectJob(data.job_id)
      jobsStore.pollJob(data.job_id)
      done++
    } catch (e) {
      ElMessage.error(`${f.name}: ${e.message}`)
      failed++
    }
  }

  submitting.value = false
  ElMessage[failed ? 'warning' : 'success'](failed ? `${done} 提交，${failed} 失败` : `${done} 个视频已提交`)
  files.value = []
  fileNames.value = []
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
          <span class="crumb-current">视频转字幕</span>
        </button>
      </template>
    </AppHeader>

    <main class="page-main">
      <header class="page-heading">
        <h1 class="page-title">视频转字幕</h1>
        <p class="page-desc">语音识别 · 自动生成 SRT · AI 校对</p>
      </header>
      <div class="workspace">
        <!-- 左侧：上传面板 -->
        <aside class="left-rail">
          <div class="panel">
            <div class="panel-head">
              <span class="panel-icon">🎙</span>
              <div>
                <h2>视频转字幕</h2>
                <p class="panel-sub">语音识别 · 自动生成 SRT</p>
              </div>
            </div>

            <div class="panel-body">
              <!-- 视频上传 -->
              <div
                class="upload-zone"
                @click="fileInput?.click()"
                @dragover.prevent
                @drop.prevent="e => { const nf = [...e.dataTransfer.files]; nf.forEach(f => { if(!files.find(x=>x.name===f.name)) { files.push(f); fileNames.push(f.name) } }) }"
              >
                <div class="upload-inner">
                  <span class="upload-icon">🎬</span>
                  <span v-if="!fileNames.length" class="upload-text">拖拽或点击选择视频（可多选）</span>
                  <span v-else class="upload-text file-selected">已选 {{ fileNames.length }} 个文件</span>
                  <span class="upload-hint">MP4 / MKV / MOV 等格式</span>
                </div>
              </div>
              <input ref="fileInput" type="file" accept="video/*" multiple style="display:none" @change="onFileSelect" />

              <!-- 文件列表 -->
              <div v-if="fileNames.length" class="file-list">
                <div v-for="(name, idx) in fileNames" :key="idx" class="file-item">
                  <span class="file-name">{{ name }}</span>
                  <button class="file-remove" @click="removeFile(idx)">✕</button>
                </div>
                <button class="clear-files" @click="clearFiles">清空列表</button>
              </div>

              <!-- 剧本 -->
              <ScriptEpisodeSelect label="选择已保存剧本" @select="onScriptSelected" @clear="clearSelectedScript" />
              <div v-if="selectedScriptLabel" class="selected-script">已选择：{{ selectedScriptLabel }}</div>

              <label class="field">
                <span class="field-label">剧本（可选，用于 AI 校对）</span>
                <textarea v-model="scriptText" rows="3" placeholder="粘贴本集剧本…" class="field-textarea"></textarea>
              </label>

              <div
                class="script-drop"
                @dragover.prevent
                @drop.prevent="onScriptDrop"
                @click="$refs.scriptInput?.click()"
              >
                <span>拖拽或点击上传 txt 剧本</span>
              </div>
              <input ref="scriptInput" type="file" accept=".txt,text/plain" style="display:none" @change="onScriptFileChange" />

              <!-- 字数上限 -->
              <label class="field">
                <span class="field-label">每行字数上限</span>
                <div class="number-row">
                  <input v-model.number="maxChars" type="number" min="1" max="50" class="number-input" />
                  <span class="number-hint">个有效字（标点不计）</span>
                </div>
              </label>

              <!-- 热词 -->
              <div class="hotword-section">
                <div class="hotword-header">
                  <span class="field-label">热词（提升语音识别准确率）</span>
                  <button
                    class="extract-btn"
                    :disabled="!scriptText.trim() || extractingHotwords"
                    @click="extractHotwords"
                  >
                    {{ extractingHotwords ? '提取中…' : '✨ AI 提取' }}
                  </button>
                </div>
                <div class="hotword-tags">
                  <span v-for="(word, idx) in hotwords" :key="idx" class="hotword-tag">
                    {{ word }}
                    <button class="tag-remove" @click="removeHotword(idx)">✕</button>
                  </span>
                  <span v-if="!hotwords.length" class="hotword-empty">无热词，可手动添加或 AI 提取</span>
                </div>
                <div class="hotword-input-row">
                  <input
                    v-model="hotwordInput"
                    type="text"
                    placeholder="输入热词，回车添加"
                    class="hotword-input"
                    @keydown="addHotwordOnEnter"
                  />
                  <button class="hotword-add-btn" :disabled="!hotwordInput.trim()" @click="addHotword">+</button>
                </div>
              </div>

              <label class="check-field">
                <input type="checkbox" v-model="useAi" class="check-input" />
                <span class="check-label">启用 AI 校对</span>
              </label>

              <button class="submit-btn" :disabled="!files.length || submitting" @click="handleSubmit">
                {{ submitting ? '提交中…' : `开始识别 (${files.length})` }}
              </button>
            </div>
          </div>
        </aside>

        <!-- 中间：任务列表 -->
        <div class="center-stage">
          <JobList type="asr" />
        </div>

        <!-- 右侧：详情 -->
        <div class="right-stage">
          <JobDetail />
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.page-shell {
  min-height: 100vh;
  background: var(--bg);
  display: flex;
  flex-direction: column;
}
.page-main {
  width: 100%;
  max-width: var(--layout-wide);
  margin: 0 auto;
  padding: var(--section-gap) 24px 40px;
  box-sizing: border-box;
}
.page-heading { margin-bottom: var(--section-gap); }
.page-title {
  margin: 0;
  font-size: var(--text-page);
  font-weight: var(--weight-page);
  letter-spacing: -0.3px;
  color: var(--text);
}
.page-desc {
  margin: 6px 0 0;
  font-size: var(--text-body);
  color: var(--text-muted);
}
.workspace {
  display: grid;
  grid-template-columns: 340px 300px minmax(0, 1fr);
  gap: var(--section-gap);
  align-items: start;
}
.left-rail { display: grid; gap: var(--space-2); }

.crumb-sep { color: var(--text-muted); opacity: 0.7; }
.crumb-current { color: var(--text); }

.panel {
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: var(--card-radius);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
  transition: box-shadow var(--ease), border-color var(--ease);
}
.panel:hover { box-shadow: var(--shadow-md); }
.panel-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px var(--space-card);
  border-bottom: 1px solid var(--border-subtle);
}
.panel-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  background: var(--primary-soft);
  color: var(--primary);
  font-size: 16px;
}
h2 {
  margin: 0;
  font-size: var(--text-section);
  font-weight: var(--weight-section);
  letter-spacing: -0.2px;
  color: var(--text);
}
.panel-sub { margin: 2px 0 0; font-size: var(--text-caption); color: var(--text-muted); }
.panel-body {
  padding: var(--space-card);
  display: grid;
  gap: 12px;
}

.upload-zone {
  padding: 22px;
  border: 1.5px dashed var(--border);
  border-radius: var(--btn-radius);
  background: var(--bg-subtle);
  cursor: pointer;
  transition: all var(--ease);
}
.upload-zone:hover {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.upload-inner { display: flex; flex-direction: column; align-items: center; gap: 6px; }
.upload-icon { font-size: 28px; }
.upload-text { font-size: 13px; font-weight: var(--weight-strong); color: var(--text-secondary); }
.upload-text.file-selected { color: var(--primary); }
.upload-hint { font-size: 11px; color: var(--text-muted); }

.file-list { display: grid; gap: 4px; max-height: 120px; overflow-y: auto; }
.file-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  transition: border-color var(--ease);
}
.file-item:hover { border-color: var(--border); }
.file-name {
  flex: 1;
  font-size: var(--text-caption);
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.field { display: grid; gap: 6px; }
.field-label {
  font-size: var(--text-caption);
  font-weight: var(--weight-strong);
  color: var(--text-secondary);
}
.field-textarea {
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--control-radius);
  background: var(--bg-elevated);
  color: var(--text);
  font-size: 13px;
  outline: none;
  resize: vertical;
  line-height: 1.6;
  font-family: inherit;
  transition: border-color var(--ease), box-shadow var(--ease);
}
.field-textarea:hover { border-color: var(--text-muted); }
.field-textarea:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--primary-soft);
}
.field-textarea::placeholder { color: var(--text-muted); }

.script-drop {
  padding: 12px;
  border: 1px dashed var(--border);
  border-radius: var(--control-radius);
  background: transparent;
  cursor: pointer;
  text-align: center;
  font-size: var(--text-caption);
  color: var(--text-muted);
  transition: all var(--ease);
}
.script-drop:hover {
  border-color: var(--primary);
  color: var(--primary);
  background: var(--primary-soft);
}
.selected-script {
  padding: 8px 12px;
  border-radius: var(--control-radius);
  background: var(--primary-soft);
  color: var(--primary);
  font-size: var(--text-caption);
  line-height: 1.5;
}

.hotword-section { display: grid; gap: 8px; }
.hotword-header { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.extract-btn:hover:not(:disabled) {
  border-color: var(--primary);
  background: var(--primary-soft);
}

.hotword-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 32px;
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: var(--control-radius);
  background: var(--bg-subtle);
}
.hotword-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 10px;
  border-radius: var(--chip-radius);
  background: var(--primary-soft);
  color: var(--primary);
  font-size: var(--text-caption);
  font-weight: var(--weight-medium);
}
.hotword-empty { font-size: 11px; color: var(--text-muted); line-height: 28px; }

.hotword-input-row { display: flex; gap: 6px; }
.hotword-input {
  flex: 1;
  padding: 6px 12px;
  border: 1px solid var(--border);
  border-radius: var(--control-radius);
  background: var(--bg-elevated);
  color: var(--text);
  font-size: var(--text-caption);
  outline: none;
  transition: border-color var(--ease), box-shadow var(--ease);
}
.hotword-input:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--primary-soft);
}
.hotword-input::placeholder { color: var(--text-muted); }
.hotword-add-btn:hover:not(:disabled) {
  border-color: var(--primary);
  background: var(--primary-soft);
}

.number-row { display: flex; align-items: center; gap: 8px; }
.number-input {
  width: 72px;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: var(--control-radius);
  background: var(--bg-elevated);
  color: var(--text);
  font-size: 13px;
  outline: none;
  text-align: center;
  transition: border-color var(--ease), box-shadow var(--ease);
}
.number-input:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--primary-soft);
}
.number-hint { font-size: 11px; color: var(--text-muted); }

.check-field { display: flex; align-items: center; gap: 8px; cursor: pointer; }
.check-input { width: 16px; height: 16px; accent-color: var(--primary); }
.check-label { font-size: var(--text-caption); font-weight: var(--weight-medium); color: var(--text-secondary); }
.submit-btn:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }
.submit-btn:active:not(:disabled) { transform: translateY(0); opacity: 1; background: var(--qc-primary-active, #245e9c); }

@media (max-width: 1200px) {
  .workspace { grid-template-columns: 340px minmax(0, 1fr); }
  .center-stage { order: -1; }
  .right-stage { grid-column: 1 / -1; }
}
@media (max-width: 768px) {
  .page-main { padding: 16px 14px 28px; }
  .workspace { grid-template-columns: 1fr; }
}
</style>
