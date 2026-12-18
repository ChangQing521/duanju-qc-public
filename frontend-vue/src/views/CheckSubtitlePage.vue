<script setup>
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useSettingsStore } from '../stores/settings'
import { authFetch, errorMessage } from '../api'
import AppHeader from '../components/AppHeader.vue'
import { ElMessage } from 'element-plus'

const router = useRouter()
const settingsStore = useSettingsStore()

// 输入
const srtInput = ref('')
const srtFileRef = ref(null)      // template ref for file input
const srtFiles = ref([])          // [{name, text}]
const maxChars = ref(9)
const scriptText = ref('')
const scriptFile = ref(null)

// 热词
const hotwords = ref([])
const hotwordInput = ref('')
const extractingHotwords = ref(false)

// 结果
const checking = ref(false)
const results = ref([])           // [{name, result}]
const activeTab = ref(0)

// ── SRT 多文件上传 ──
async function onSrtFileChange(e) {
  const newFiles = [...e.target.files]
  for (const f of newFiles) {
    if (srtFiles.value.some(x => x.name === f.name)) continue
    try {
      const text = await f.text()
      srtFiles.value.push({ name: f.name, text })
    } catch {}
  }
  e.target.value = ''
}

function onSrtDrop(e) {
  e.preventDefault()
  const dropped = [...e.dataTransfer.files]
  for (const f of dropped) {
    if (srtFiles.value.some(x => x.name === f.name)) continue
    f.text().then(text => srtFiles.value.push({ name: f.name, text }))
  }
}

function removeSrtFile(idx) {
  srtFiles.value.splice(idx, 1)
}

function addPastedSrt() {
  const text = srtInput.value.trim()
  if (!text) return
  const name = `粘贴内容 #${srtFiles.value.length + 1}`
  srtFiles.value.push({ name, text })
  srtInput.value = ''
  ElMessage.success(`已添加 ${name}`)
}

// ── 剧本上传 ──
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

// ── 热词管理 ──
function addHotword() {
  const word = hotwordInput.value.trim()
  if (!word) return
  if (!hotwords.value.includes(word)) hotwords.value.push(word)
  hotwordInput.value = ''
}

function addHotwordOnEnter(e) {
  if (e.key === 'Enter') { e.preventDefault(); addHotword() }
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

// ── 批量检测 ──
async function handleCheck() {
  if (!srtFiles.value.length) {
    ElMessage.warning('请先添加 SRT 文件')
    return
  }
  checking.value = true
  results.value = []
  activeTab.value = 0

  const total = srtFiles.value.length
  let done = 0, failed = 0

  // 并行发送所有请求
  const promises = srtFiles.value.map(async (srt) => {
    try {
      const resp = await authFetch('/api/qc/check-subtitle-chars', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          srt_text: srt.text,
          max_chars: maxChars.value,
          script_text: scriptText.value.trim(),
          hotwords: hotwords.value,
        }),
      })
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: '请求失败' }))
        throw new Error(err.detail || `HTTP ${resp.status}`)
      }
      const data = await resp.json()
      done++
      return { name: srt.name, result: data, error: null }
    } catch (e) {
      failed++
      return { name: srt.name, result: null, error: e.message }
    }
  })

  results.value = await Promise.all(promises)
  checking.value = false

  if (failed) {
    ElMessage.warning(`${done} 个完成，${failed} 个失败`)
  } else {
    const totalViolations = results.value.reduce((s, r) => s + (r.result?.violation_count || 0), 0)
    const totalHotwords = results.value.reduce((s, r) => s + (r.result?.hotword_issue_count || 0), 0)
    if (totalViolations === 0 && totalHotwords === 0) {
      ElMessage.success(`${total} 个文件全部通过`)
    } else {
      ElMessage.warning(`发现 ${totalViolations} 条字数超标，${totalHotwords} 条热词问题`)
    }
  }
}

// ── 全局汇总 ──
const totalViolations = computed(() => results.value.reduce((s, r) => s + (r.result?.violation_count || 0), 0))
const totalHotwordIssues = computed(() => results.value.reduce((s, r) => s + (r.result?.hotword_issue_count || 0), 0))
const totalSubtitles = computed(() => results.value.reduce((s, r) => s + (r.result?.total_subtitles || 0), 0))
</script>

<template>
  <div class="page-shell">
    <AppHeader>
      <template #nav>
        <button class="back-btn" @click="router.push('/')"><span>←</span> 首页</button>
      </template>
    </AppHeader>

    <main class="page-main">
      <div class="workspace">
        <!-- 左侧：输入面板 -->
        <aside class="left-rail">
          <div class="panel">
            <div class="panel-head">
              <span class="panel-icon">📏</span>
              <div>
                <h2>字幕字数检测</h2>
                <p class="panel-sub">批量校验 · 热词校对</p>
              </div>
            </div>

            <div class="panel-body">
              <!-- SRT 多文件上传 -->
              <div
                class="upload-zone"
                @click="srtFileRef?.click()"
                @dragover.prevent
                @drop.prevent="onSrtDrop"
              >
                <div class="upload-inner">
                  <span class="upload-icon">📄</span>
                  <span class="upload-text">拖拽或点击选择 SRT 文件（可多选）</span>
                </div>
              </div>
              <input ref="srtFileRef" type="file" accept=".srt,text/plain" multiple style="display:none" @change="onSrtFileChange" />

              <!-- 粘贴区 -->
              <div class="paste-row">
                <textarea v-model="srtInput" rows="2" placeholder="或在此粘贴 SRT 内容…" class="paste-area" @dragover.prevent @drop.prevent="onSrtDrop"></textarea>
                <button class="paste-add-btn" :disabled="!srtInput.trim()" @click="addPastedSrt">添加</button>
              </div>

              <!-- 文件列表 -->
              <div v-if="srtFiles.length" class="file-list">
                <div v-for="(f, idx) in srtFiles" :key="idx" class="file-item">
                  <span class="file-icon">📄</span>
                  <span class="file-name">{{ f.name }}</span>
                  <button class="file-remove" @click="removeSrtFile(idx)">✕</button>
                </div>
                <button class="clear-btn" @click="srtFiles = []">清空全部</button>
              </div>

              <!-- 字数上限 -->
              <label class="field">
                <span class="field-label">每行字数上限</span>
                <div class="number-row">
                  <input v-model.number="maxChars" type="number" min="1" max="50" class="number-input" />
                  <span class="number-hint">个有效字（标点不计）</span>
                </div>
              </label>

              <!-- 剧本 -->
              <label class="field">
                <span class="field-label">剧本（可选，用于热词校对）</span>
                <textarea v-model="scriptText" rows="3" placeholder="粘贴本集剧本…" class="field-textarea" @dragover.prevent @drop.prevent="onScriptDrop"></textarea>
              </label>
              <div class="file-row">
                <label class="file-btn">
                  📄 上传 TXT
                  <input type="file" accept=".txt,text/plain" style="display:none" @change="onScriptFileChange" />
                </label>
                <span v-if="scriptFile" class="file-tag">{{ scriptFile.name }}</span>
              </div>

              <!-- 热词 -->
              <div class="hotword-section">
                <div class="hotword-header">
                  <span class="field-label">热词</span>
                  <button class="extract-btn" :disabled="!scriptText.trim() || extractingHotwords" @click="extractHotwords">
                    {{ extractingHotwords ? '提取中…' : '✨ AI 提取' }}
                  </button>
                </div>
                <div class="hotword-tags">
                  <span v-for="(word, idx) in hotwords" :key="idx" class="hotword-tag">
                    {{ word }}
                    <button class="tag-remove" @click="removeHotword(idx)">✕</button>
                  </span>
                  <span v-if="!hotwords.length" class="hotword-empty">可手动添加或从剧本 AI 提取</span>
                </div>
                <div class="hotword-input-row">
                  <input v-model="hotwordInput" type="text" placeholder="输入热词，回车添加" class="hotword-input" @keydown="addHotwordOnEnter" />
                  <button class="hotword-add-btn" :disabled="!hotwordInput.trim()" @click="addHotword">+</button>
                </div>
              </div>

              <button class="submit-btn" :disabled="!srtFiles.length || checking" @click="handleCheck">
                {{ checking ? '检测中…' : `开始检测 (${srtFiles.length})` }}
              </button>
            </div>
          </div>
        </aside>

        <!-- 右侧：结果 -->
        <div class="result-stage">
          <!-- 空状态 -->
          <div v-if="!results.length && !checking" class="empty-state">
            <span class="empty-icon">📏</span>
            <p>添加 SRT 文件后点击「开始检测」</p>
          </div>

          <!-- 检测中 -->
          <div v-if="checking" class="empty-state">
            <span class="empty-icon spin">⏳</span>
            <p>正在检测 {{ srtFiles.length }} 个文件…</p>
          </div>

          <!-- 结果 -->
          <div v-if="results.length && !checking" class="result-content">
            <!-- 全局汇总 -->
            <div class="summary-bar">
              <div class="summary-item">
                <span class="summary-label">文件数</span>
                <span class="summary-value">{{ results.length }}</span>
              </div>
              <div class="summary-item">
                <span class="summary-label">字幕总数</span>
                <span class="summary-value">{{ totalSubtitles }}</span>
              </div>
              <div class="summary-item" :class="{ 'has-error': totalViolations > 0 }">
                <span class="summary-label">字数超标</span>
                <span class="summary-value">{{ totalViolations }}</span>
              </div>
              <div class="summary-item" :class="{ 'has-error': totalHotwordIssues > 0 }">
                <span class="summary-label">热词问题</span>
                <span class="summary-value">{{ totalHotwordIssues }}</span>
              </div>
            </div>

            <!-- 文件标签页 -->
            <div class="tab-bar">
              <button
                v-for="(r, i) in results"
                :key="i"
                class="tab-btn"
                :class="{ active: activeTab === i, 'has-error': r.error || (r.result?.violation_count > 0) || (r.result?.hotword_issue_count > 0) }"
                @click="activeTab = i"
              >
                <span class="tab-dot" :class="r.error ? 'dot-error' : ((r.result?.violation_count || 0) + (r.result?.hotword_issue_count || 0)) > 0 ? 'dot-warn' : 'dot-pass'"></span>
                {{ r.name }}
              </button>
            </div>

            <!-- 当前文件结果 -->
            <div v-if="results[activeTab]" class="tab-panel">
              <div v-if="results[activeTab].error" class="error-box">
                ❌ {{ results[activeTab].error }}
              </div>

              <div v-else>
                <!-- 单文件摘要 -->
                <div class="file-summary">
                  <span>{{ results[activeTab].name }}</span>
                  <span class="sep">·</span>
                  <span>{{ results[activeTab].result.total_subtitles }} 条字幕</span>
                  <span class="sep">·</span>
                  <span :class="{ 'err': results[activeTab].result.violation_count > 0 }">
                    {{ results[activeTab].result.violation_count }} 条超标
                  </span>
                  <span class="sep">·</span>
                  <span :class="{ 'err': results[activeTab].result.hotword_issue_count > 0 }">
                    {{ results[activeTab].result.hotword_issue_count }} 条热词问题
                  </span>
                </div>

                <!-- 字数超标表 -->
                <div v-if="results[activeTab].result.violations.length" class="result-section">
                  <h3 class="section-title">📏 字数超标 ({{ results[activeTab].result.violation_count }})</h3>
                  <div class="table-wrap">
                    <table class="result-table">
                      <thead>
                        <tr>
                          <th class="col-idx">#</th>
                          <th class="col-time">时间</th>
                          <th class="col-text">字幕文本</th>
                          <th class="col-count">字数</th>
                          <th class="col-over">超出</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="(v, i) in results[activeTab].result.violations" :key="i">
                          <td class="col-idx">{{ v.subtitle_index }}</td>
                          <td class="col-time">{{ v.display_range }}</td>
                          <td class="col-text">{{ v.line }}</td>
                          <td class="col-count">{{ v.effective_chars }}</td>
                          <td class="col-over over-value">+{{ v.effective_chars - v.max_chars }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <!-- 热词问题表 -->
                <div v-if="results[activeTab].result.hotword_issues.length" class="result-section">
                  <h3 class="section-title">🔤 热词问题 ({{ results[activeTab].result.hotword_issue_count }})</h3>
                  <div class="table-wrap">
                    <table class="result-table">
                      <thead>
                        <tr>
                          <th class="col-idx">#</th>
                          <th class="col-text">字幕文本</th>
                          <th class="col-wrong">错误写法</th>
                          <th class="col-correct">正确写法</th>
                          <th class="col-reason">说明</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="(h, i) in results[activeTab].result.hotword_issues" :key="i">
                          <td class="col-idx">{{ h.subtitle_index }}</td>
                          <td class="col-text">{{ h.original_text }}</td>
                          <td class="col-wrong wrong-word">{{ h.wrong_word }}</td>
                          <td class="col-correct correct-word">{{ h.correct_word }}</td>
                          <td class="col-reason">{{ h.reason }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <!-- 全部通过 -->
                <div v-if="!results[activeTab].result.violations.length && !results[activeTab].result.hotword_issues.length" class="pass-state">
                  <span class="pass-icon">✅</span>
                  <p>全部通过，未发现字数超标或热词问题</p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.page-shell { min-height: 100vh; background: var(--qc-base); }
.page-main { max-width: 1480px; margin: 0 auto; padding: 16px 24px 32px; }
.workspace { display: grid; grid-template-columns: 380px minmax(0, 1fr); gap: 12px; align-items: start; }
.left-rail { display: grid; gap: 12px; }

.panel { background: var(--qc-surface); border: 1px solid var(--qc-border-subtle); border-radius: 12px; overflow: hidden; }
.panel-head { display: flex; align-items: center; gap: 12px; padding: 14px 18px; border-bottom: 1px solid var(--qc-border-subtle); }
.panel-icon { width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; border-radius: 6px; background: var(--qc-amber-dim); color: var(--qc-amber); font-size: 16px; }
h2 { margin: 0; font-size: 14px; font-weight: 700; color: var(--qc-text); }
.panel-sub { margin: 1px 0 0; font-size: 11px; color: var(--qc-text-muted); }
.panel-body { padding: 14px 18px; display: grid; gap: 10px; }

.upload-zone {
  padding: 16px; border: 2px dashed var(--qc-border); border-radius: 10px;
  background: var(--qc-raised); cursor: pointer; transition: all 0.2s;
}
.upload-zone:hover { border-color: var(--qc-amber); background: var(--qc-amber-dim); }
.upload-inner { display: flex; flex-direction: column; align-items: center; gap: 4px; }
.upload-icon { font-size: 22px; }
.upload-text { font-size: 12px; font-weight: 600; color: var(--qc-text-dim); }

.paste-row { display: flex; gap: 6px; }
.paste-area {
  flex: 1; padding: 6px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 6px;
  background: var(--qc-raised); color: var(--qc-text); font-size: 12px; outline: none;
  resize: vertical; line-height: 1.5; font-family: inherit; transition: border-color 0.15s;
}
.paste-area:focus { border-color: var(--qc-amber); }
.paste-area::placeholder { color: var(--qc-text-muted); }
.paste-add-btn:hover:not(:disabled) { border-color: var(--qc-amber); background: var(--qc-amber-dim); }

.file-list { display: grid; gap: 3px; max-height: 140px; overflow-y: auto; }
.file-item {
  display: flex; align-items: center; gap: 6px; padding: 4px 8px;
  border-radius: 4px; background: var(--qc-raised); border: 1px solid var(--qc-border-subtle);
}
.file-icon { font-size: 12px; }
.file-name { flex: 1; font-size: 11px; color: var(--qc-text-dim); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.field { display: grid; gap: 5px; }
.field-label { font-size: 11px; font-weight: 600; color: var(--qc-text-muted); text-transform: uppercase; letter-spacing: 0.3px; }
.field-textarea {
  padding: 8px 12px; border: 1px solid var(--qc-border-subtle); border-radius: 6px;
  background: var(--qc-raised); color: var(--qc-text); font-size: 13px; outline: none;
  resize: vertical; line-height: 1.6; font-family: inherit; transition: border-color 0.15s;
}
.field-textarea:focus { border-color: var(--qc-amber); }
.field-textarea::placeholder { color: var(--qc-text-muted); }

.file-row { display: flex; align-items: center; gap: 8px; }
.file-btn {
  padding: 5px 12px; border: 1px dashed var(--qc-border); border-radius: 6px;
  background: transparent; color: var(--qc-text-muted); font-size: 11px;
  cursor: pointer; transition: all 0.15s;
}
.file-btn:hover { border-color: var(--qc-amber); color: var(--qc-amber); }
.file-tag { font-size: 11px; color: var(--qc-text-dim); }

.number-row { display: flex; align-items: center; gap: 8px; }
.number-input {
  width: 70px; padding: 5px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 6px;
  background: var(--qc-raised); color: var(--qc-text); font-size: 13px; outline: none; text-align: center;
  transition: border-color 0.15s;
}
.number-input:focus { border-color: var(--qc-amber); }
.number-hint { font-size: 11px; color: var(--qc-text-muted); }

/* 热词 */
.hotword-section { display: grid; gap: 6px; }
.hotword-header { display: flex; align-items: center; justify-content: space-between; }
.extract-btn:hover:not(:disabled) { border-color: var(--qc-amber); background: var(--qc-amber-dim); }
.hotword-tags {
  display: flex; flex-wrap: wrap; gap: 5px; min-height: 28px;
  padding: 6px 8px; border: 1px solid var(--qc-border-subtle); border-radius: 6px;
  background: var(--qc-raised);
}
.hotword-tag {
  display: inline-flex; align-items: center; gap: 4px;
  padding: 2px 8px; border-radius: 4px; background: var(--qc-amber-dim);
  color: var(--qc-amber); font-size: 12px; font-weight: 500;
}
.hotword-empty { font-size: 11px; color: var(--qc-text-muted); line-height: 28px; }
.hotword-input-row { display: flex; gap: 4px; }
.hotword-input {
  flex: 1; padding: 5px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 6px;
  background: var(--qc-raised); color: var(--qc-text); font-size: 12px; outline: none;
  transition: border-color 0.15s;
}
.hotword-input:focus { border-color: var(--qc-amber); }
.hotword-input::placeholder { color: var(--qc-text-muted); }
.hotword-add-btn:hover:not(:disabled) { border-color: var(--qc-amber); background: var(--qc-amber-dim); }
.submit-btn:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }

/* 结果区 */
.result-stage {
  min-height: 400px;
  background: var(--qc-surface); border: 1px solid var(--qc-border-subtle); border-radius: 12px;
  padding: 20px;
}
.empty-state, .pass-state {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  height: 300px; gap: 12px; color: var(--qc-text-muted);
}
.empty-icon, .pass-icon { font-size: 48px; }
.pass-state { height: auto; padding: 40px 0; }
.pass-state p { color: var(--qc-green); font-weight: 600; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }

.summary-bar {
  display: flex; gap: 16px; padding: 12px 16px; margin-bottom: 16px;
  background: var(--qc-raised); border-radius: 8px; border: 1px solid var(--qc-border-subtle);
}
.summary-item { display: flex; flex-direction: column; align-items: center; gap: 2px; }
.summary-label { font-size: 10px; color: var(--qc-text-muted); text-transform: uppercase; letter-spacing: 0.5px; }
.summary-value { font-size: 18px; font-weight: 700; color: var(--qc-text); }
.summary-item.has-error .summary-value { color: var(--qc-red); }

/* 标签页 */
.tab-bar {
  display: flex; gap: 4px; margin-bottom: 12px; overflow-x: auto;
  padding-bottom: 4px; border-bottom: 1px solid var(--qc-border-subtle);
}
.tab-btn {
  display: flex; align-items: center; gap: 5px;
  padding: 6px 12px; border: 1px solid transparent; border-bottom: none;
  border-radius: 6px 6px 0 0; background: transparent;
  color: var(--qc-text-muted); font-size: 11px; font-weight: 600;
  cursor: pointer; white-space: nowrap; transition: all 0.15s;
}
.tab-btn:hover { color: var(--qc-text-dim); background: var(--qc-raised); }
.tab-btn.active { color: var(--qc-text); background: var(--qc-surface); border-color: var(--qc-border-subtle); border-bottom-color: var(--qc-surface); margin-bottom: -1px; }
.tab-btn.has-error .tab-dot { background: var(--qc-red); }
.tab-dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
.dot-pass { background: var(--qc-green); }
.dot-warn { background: var(--qc-amber); }
.dot-error { background: var(--qc-red); }

.tab-panel { animation: fadeIn 0.15s ease; }
@keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }

.file-summary {
  display: flex; align-items: center; gap: 6px; padding: 8px 12px;
  margin-bottom: 12px; background: var(--qc-raised); border-radius: 6px;
  font-size: 12px; color: var(--qc-text-dim); flex-wrap: wrap;
}
.sep { color: var(--qc-text-muted); }
.err { color: var(--qc-red); font-weight: 600; }

.error-box {
  padding: 16px; border-radius: 8px; background: var(--qc-red-dim);
  color: var(--qc-red); font-size: 13px;
}

.result-section { margin-bottom: 20px; }
.section-title { margin: 0 0 10px; font-size: 13px; font-weight: 700; color: var(--qc-text-dim); }

.table-wrap { overflow-x: auto; border-radius: 8px; border: 1px solid var(--qc-border-subtle); }
.result-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.result-table th {
  padding: 8px 12px; text-align: left; font-size: 10px; font-weight: 700;
  color: var(--qc-text-muted); text-transform: uppercase; letter-spacing: 0.5px;
  background: var(--qc-raised); border-bottom: 1px solid var(--qc-border-subtle);
}
.result-table td {
  padding: 7px 12px; border-bottom: 1px solid var(--qc-border-subtle);
  color: var(--qc-text-dim); vertical-align: top;
}
.result-table tr:last-child td { border-bottom: none; }
.result-table tr:hover td { background: var(--qc-raised); }

.col-idx { width: 40px; text-align: center; }
.col-time { width: 130px; white-space: nowrap; font-family: monospace; font-size: 11px; }
.col-count { width: 50px; text-align: center; }
.col-over { width: 50px; text-align: center; }
.over-value { color: var(--qc-red); font-weight: 700; }
.col-wrong { width: 100px; }
.wrong-word { color: var(--qc-red); font-weight: 600; }
.col-correct { width: 100px; }
.correct-word { color: var(--qc-green); font-weight: 600; }
.col-reason { min-width: 150px; }

@media (max-width: 900px) {
  .workspace { grid-template-columns: 1fr; }
}
</style>
