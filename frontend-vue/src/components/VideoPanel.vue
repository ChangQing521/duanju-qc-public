<script setup>
import { onUnmounted, ref } from 'vue'
import { useJobsStore } from '../stores/jobs'
import { ElMessage } from 'element-plus'

const jobsStore = useJobsStore()
const dramaName = ref('')
const fileInput = ref(null)
const fileNames = ref([])
const files = ref([])
const submitting = ref(false)
const previewUrl = ref('')
const checkSpecs = ref(true)
const resolution = ref('both')
const expectedFps = ref(24)

function onFileSelect(e) {
  const newFiles = [...e.target.files]
  if (!newFiles.length) return
  for (const f of newFiles) {
    if (!files.value.find(x => x.name === f.name && x.size === f.size)) {
      files.value.push(f)
      fileNames.value.push(f.name)
    }
  }
  // 预览最后一个文件（先释放旧的 Blob URL，避免反复选择文件泄漏内存）
  if (newFiles.length) {
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = URL.createObjectURL(newFiles[newFiles.length - 1])
  }
  fileInput.value.value = ''
}

function removeFile(idx) {
  files.value.splice(idx, 1)
  fileNames.value.splice(idx, 1)
  if (!files.value.length) {
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = ''
  }
}

function clearFiles() {
  files.value = []
  fileNames.value = []
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
}

function onDrop(e) {
  e.preventDefault()
  const newFiles = [...e.dataTransfer.files].filter(f => f.type.startsWith('video/'))
  for (const f of newFiles) {
    if (!files.value.find(x => x.name === f.name && x.size === f.size)) {
      files.value.push(f)
      fileNames.value.push(f.name)
    }
  }
  if (newFiles.length) {
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = URL.createObjectURL(newFiles[newFiles.length - 1])
  }
}

onUnmounted(() => {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
})

async function handleSubmit() {
  if (!files.value.length) { ElMessage.warning('请先选择视频文件'); return }
  submitting.value = true
  let done = 0, failed = 0
  for (const f of files.value) {
    const fd = new FormData()
    const name = dramaName.value.trim() ? `${dramaName.value.trim()}/${f.name}` : f.name
    fd.append('video', f, name)
    fd.append('check_specs', checkSpecs.value)
    fd.append('resolution', resolution.value)
    fd.append('expected_fps', expectedFps.value)
    try { await jobsStore.submitByUpload(fd, 'video'); done++ } catch { failed++ }
  }
  submitting.value = false
  ElMessage[failed ? 'warning' : 'success'](failed ? `${done} 提交，${failed} 失败` : `${done} 个视频已提交`)
  clearFiles()
}
</script>

<template>
  <div class="panel">
    <div class="panel-head">
      <span class="panel-icon">▶</span>
      <div>
        <h2>视频检测</h2>
        <p class="panel-sub">规格 · 黑帧 · 闪帧</p>
      </div>
    </div>

    <div class="panel-body">
      <label class="field">
        <span class="field-label">剧名</span>
        <input v-model="dramaName" type="text" placeholder="可选，如：下山后我横扫一切" class="field-input" />
      </label>

      <!-- 规格检测选项 -->
      <div class="spec-section">
        <label class="check-field">
          <input type="checkbox" v-model="checkSpecs" class="check-input" />
          <span class="check-label">检查视频规格</span>
        </label>
        <div v-if="checkSpecs" class="resolution-row">
          <button
            class="res-btn" :class="{ active: resolution === 'both' }"
            @click="resolution = 'both'"
          >两者皆可</button>
          <button
            class="res-btn" :class="{ active: resolution === 'portrait' }"
            @click="resolution = 'portrait'"
          >竖屏 1080×1920</button>
          <button
            class="res-btn" :class="{ active: resolution === 'landscape' }"
            @click="resolution = 'landscape'"
          >横屏 1920×1080</button>
        </div>
        <div v-if="checkSpecs" class="fps-row">
          <span class="fps-label">帧率要求</span>
          <button
            class="fps-btn" :class="{ active: expectedFps === 24 }"
            @click="expectedFps = 24"
          >24p</button>
          <button
            class="fps-btn" :class="{ active: expectedFps === 25 }"
            @click="expectedFps = 25"
          >25p</button>
        </div>
      </div>

      <!-- 视频拖拽上传 -->
      <div
        class="upload-zone"
        :class="{ 'has-file': fileNames.length }"
        @click="fileInput?.click()"
        @dragover.prevent
        @drop.prevent="onDrop"
      >
        <div class="upload-inner">
          <span class="upload-icon">↑</span>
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

      <button class="submit-btn" :disabled="!files.length || submitting" @click="handleSubmit">
        {{ submitting ? '提交中…' : `检测视频 (${files.length})` }}
      </button>
    </div>

    <video v-if="previewUrl" :src="previewUrl" controls preload="metadata" class="preview" />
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
  background: var(--qc-amber-dim);
  color: var(--qc-amber);
  font-size: 14px;
  font-weight: 700;
}

h2 { margin: 0; font-size: 14px; font-weight: 700; color: var(--qc-text); }
.panel-sub { margin: 1px 0 0; font-size: 11px; color: var(--qc-text-muted); }

.panel-body {
  padding: 14px 18px;
  display: grid;
  gap: 10px;
}

.field { display: grid; gap: 6px; }
.field-label { font-size: 11px; font-weight: 600; color: var(--qc-text-muted); letter-spacing: 0.3px; text-transform: uppercase; }
.field-input {
  padding: 8px 12px;
  border: 1px solid var(--qc-border-subtle);
  border-radius: 6px;
  background: var(--qc-raised);
  color: var(--qc-text);
  font-size: 13px;
  outline: none;
  transition: border-color 0.15s;
}
.field-input:focus { border-color: var(--qc-amber); }
.field-input::placeholder { color: var(--qc-text-muted); }

.upload-zone {
  padding: 20px;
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
.upload-icon { font-size: 24px; color: var(--qc-text-muted); }
.upload-text { font-size: 13px; font-weight: 600; color: var(--qc-text-dim); }
.upload-text.file-selected { color: var(--qc-amber); }
.upload-hint { font-size: 11px; color: var(--qc-text-muted); }

.file-list { display: grid; gap: 4px; max-height: 120px; overflow-y: auto; }
.file-item { display: flex; align-items: center; gap: 8px; padding: 5px 8px; border-radius: 4px; background: var(--qc-raised); border: 1px solid var(--qc-border-subtle); }
.file-name { flex: 1; font-size: 12px; color: var(--qc-text-dim); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.spec-section { display: grid; gap: 6px; }
.check-field { display: flex; align-items: center; gap: 8px; cursor: pointer; }
.check-input { width: 16px; height: 16px; accent-color: var(--qc-amber); }
.check-label { font-size: 12px; font-weight: 500; color: var(--qc-text-dim); }
.resolution-row { display: flex; gap: 4px; }
.res-btn {
  flex: 1; padding: 5px 8px; border: 1px solid var(--qc-border-subtle); border-radius: 4px;
  background: var(--qc-raised); color: var(--qc-text-muted); font-size: 11px; font-weight: 600;
  cursor: pointer; transition: all 0.15s; white-space: nowrap;
}
.res-btn:hover { border-color: var(--qc-border); color: var(--qc-text-dim); }
.res-btn.active { border-color: var(--qc-amber); background: var(--qc-amber-dim); color: var(--qc-amber); }

.fps-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.fps-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--qc-text-muted);
  white-space: nowrap;
}
.fps-btn {
  flex: 1; padding: 5px 8px; border: 1px solid var(--qc-border-subtle); border-radius: 4px;
  background: var(--qc-raised); color: var(--qc-text-muted); font-size: 11px; font-weight: 600;
  cursor: pointer; transition: all 0.15s; white-space: nowrap;
}
.fps-btn:hover { border-color: var(--qc-border); color: var(--qc-text-dim); }
.fps-btn.active { border-color: var(--qc-amber); background: var(--qc-amber-dim); color: var(--qc-amber); }
.submit-btn:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }

.preview {
  width: 100%;
  border-top: 1px solid var(--qc-border-subtle);
  background: #000;
  aspect-ratio: 16 / 9;
  display: block;
}
</style>
