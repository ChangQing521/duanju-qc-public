<script setup>
import { ref } from 'vue'
import { useJobsStore } from '../stores/jobs'
import { useSettingsStore } from '../stores/settings'
import { ElMessage } from 'element-plus'
import ScriptEpisodeSelect from './ScriptEpisodeSelect.vue'
import BatchSubtitlePanel from './BatchSubtitlePanel.vue'
import { errorMessage } from '../api'

const jobsStore = useJobsStore()
const settingsStore = useSettingsStore()

// SRT file
const srtInput = ref(null)
const srtName = ref('')

// Script
const scriptText = ref('')
const scriptFile = ref(null)
const selectedScriptLabel = ref('')

const useAi = ref(false)
const submitting = ref(false)
const maxChars = ref(9)

function onSrtSelect(e) {
  const f = e.target.files[0]
  if (!f) return
  srtName.value = f.name
  srtInput.value._file = f
}

function clearSrt() {
  srtName.value = ''
  if (srtInput.value) { srtInput.value.value = ''; srtInput.value._file = null }
}

function onSrtDrop(e) {
  e.preventDefault()
  const f = e.dataTransfer.files[0]
  if (f && (f.name.endsWith('.srt') || f.type === 'text/plain')) {
    srtName.value = f.name
    srtInput.value._file = f
  }
}

async function onScriptFileChange(e) {
  const f = e.target.files[0]
  if (!f) return
  scriptFile.value = f
  try { scriptText.value = await f.text() } catch {}
}

function onScriptDrop(e) {
  e.preventDefault()
  const f = e.dataTransfer.files[0]
  if (f) {
    scriptFile.value = f
    f.text().then(t => scriptText.value = t)
  }
}

function onScriptSelected(episode) {
  scriptText.value = episode.content || ''
  selectedScriptLabel.value = `${episode.project?.title || '剧本'} / ${episode.title}`
}

function clearSelectedScript() {
  selectedScriptLabel.value = ''
}

async function handleSubmit() {
  const f = srtInput.value?._file
  if (!f) { ElMessage.warning('请先选择 SRT 文件'); return }
  if (useAi.value && !scriptText.value.trim()) { ElMessage.warning('请粘贴剧本'); return }
  if (useAi.value && !settingsStore.deepseek.configured) { ElMessage.warning('请先配置 AI API Key'); return }
  submitting.value = true
  try {
    const fd = new FormData()
    fd.append('srt', f)
    fd.append('script_text', scriptText.value.trim())
    fd.append('use_ai', useAi.value)
    fd.append('max_chars', maxChars.value)
    await jobsStore.submitByUpload(fd, 'subtitle')
    ElMessage.success('字幕校对已提交')
    clearSrt()
  } catch (e) {
    ElMessage.error(errorMessage(e, '提交失败'))
  }
  finally { submitting.value = false }
}
</script>

<template>
  <div class="panel">
    <div class="panel-head">
      <span class="panel-icon">Aa</span>
      <div>
        <h2>字幕校对</h2>
        <p class="panel-sub">错字 · 专名 · 断句 · 字数</p>
      </div>
    </div>

    <div class="panel-body">
      <!-- SRT 拖拽上传 -->
      <div
        class="upload-zone"
        :class="{ 'has-file': srtName }"
        @click="srtInput?.click()"
        @dragover.prevent
        @drop.prevent="onSrtDrop"
      >
        <div class="upload-inner">
          <span class="upload-icon">Aa</span>
          <span v-if="!srtName" class="upload-text">拖拽或点击选择 SRT 字幕</span>
          <span v-else class="upload-text file-selected">{{ srtName }}</span>
        </div>
      </div>
      <input ref="srtInput" type="file" accept=".srt,text/plain" style="display:none" @change="onSrtSelect" />
      <button v-if="srtName" class="clear-file-btn" @click="clearSrt">重新选择</button>

      <!-- 剧本 -->
      <ScriptEpisodeSelect label="选择已保存剧本" @select="onScriptSelected" @clear="clearSelectedScript" />
      <div v-if="selectedScriptLabel" class="selected-script">已选择：{{ selectedScriptLabel }}</div>

      <label class="field">
        <span class="field-label">剧本内容</span>
        <textarea v-model="scriptText" rows="4" placeholder="粘贴本集剧本…" class="field-textarea"></textarea>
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

      <label class="check-field">
        <input type="checkbox" v-model="useAi" class="check-input" />
        <span class="check-label">AI 对照剧本校对</span>
      </label>

      <button
        class="submit-btn"
        :disabled="!srtName || submitting"
        @click="handleSubmit"
      >
        {{ submitting ? '提交中…' : '开始校对' }}
      </button>

      <BatchSubtitlePanel />
    </div>
  </div>
</template>

<style scoped>
.panel {
  background: var(--qc-surface);
  border: 1px solid var(--qc-border-subtle);
  border-radius: 12px;
  overflow: hidden;
}

.panel-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--qc-border-subtle);
}

.panel-icon {
  width: 32px; height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: var(--qc-raised);
  color: var(--qc-text-dim);
  font-size: 12px;
  font-weight: 800;
  font-family: "SF Mono", "Consolas", monospace;
}

h2 { margin: 0; font-size: 14px; font-weight: 700; color: var(--qc-text); }
.panel-sub { margin: 1px 0 0; font-size: 11px; color: var(--qc-text-muted); }

.panel-body {
  padding: 14px 18px;
  display: grid;
  gap: 10px;
}

.upload-zone {
  padding: 16px;
  border: 2px dashed var(--qc-border);
  border-radius: 10px;
  background: var(--qc-raised);
  cursor: pointer;
  transition: all 0.2s;
  text-align: center;
}
.upload-zone:hover { border-color: var(--qc-amber); background: var(--qc-amber-dim); }
.upload-zone.has-file { border-color: var(--qc-amber); border-style: solid; }
.upload-inner { display: flex; flex-direction: column; align-items: center; gap: 6px; }
.upload-icon { font-size: 18px; font-weight: 800; color: var(--qc-text-muted); font-family: "SF Mono", "Consolas", monospace; }
.upload-text { font-size: 13px; font-weight: 600; color: var(--qc-text-dim); }
.upload-text.file-selected { color: var(--qc-amber); }

.field { display: grid; gap: 6px; }
.field-label { font-size: 11px; font-weight: 600; color: var(--qc-text-muted); letter-spacing: 0.3px; text-transform: uppercase; }
.field-textarea {
  padding: 8px 12px;
  border: 1px solid var(--qc-border-subtle);
  border-radius: 6px;
  background: var(--qc-raised);
  color: var(--qc-text);
  font-size: 13px;
  outline: none;
  resize: vertical;
  line-height: 1.6;
  font-family: inherit;
  transition: border-color 0.15s;
}
.field-textarea:focus { border-color: var(--qc-amber); }
.field-textarea::placeholder { color: var(--qc-text-muted); }

.script-drop {
  padding: 10px;
  border: 1px dashed var(--qc-border);
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
  text-align: center;
  font-size: 12px;
  color: var(--qc-text-muted);
  transition: all 0.15s;
}
.script-drop:hover { border-color: var(--qc-amber); color: var(--qc-amber); }
.selected-script {
  padding: 7px 10px; border-radius: 6px; background: var(--qc-amber-dim);
  color: var(--qc-amber); font-size: 12px; line-height: 1.5;
}

.check-field {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}
.check-input {
  width: 16px; height: 16px;
  accent-color: var(--qc-amber);
}
.check-label { font-size: 12px; font-weight: 500; color: var(--qc-text-dim); }
.number-row { display: flex; align-items: center; gap: 8px; }
.number-input {
  width: 70px; padding: 5px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 6px;
  background: var(--qc-raised); color: var(--qc-text); font-size: 13px; outline: none; text-align: center;
  transition: border-color 0.15s;
}
.number-input:focus { border-color: var(--qc-amber); }
.number-hint { font-size: 11px; color: var(--qc-text-muted); }
.submit-btn:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }
</style>
