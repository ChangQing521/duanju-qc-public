<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { authFetch, errorMessage } from '../../api'
import { useSettingsStore } from '../../stores/settings'

const settingsStore = useSettingsStore()

const config = ref({ max_concurrent_jobs: 4, features: {}, devices: [], asr_device: 'cpu' })
const saving = ref(false)

const aiForm = ref({ api_key: '', model: '', base_url: '', preserve_api_key: true })
const rules = ref([{ source: '', target: '' }])
const aiSaving = ref(false)
const aiTesting = ref(false)

async function loadConfig() {
  try {
    const resp = await authFetch('/api/admin/config')
    if (resp.ok) config.value = await resp.json()
  } catch {}
}

async function saveConfig() {
  saving.value = true
  try {
    await authFetch('/api/admin/config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        max_concurrent_jobs: config.value.max_concurrent_jobs,
        features: config.value.features,
        asr_device: config.value.asr_device || 'cpu',
      }),
    })
    // 保存功能开关到 localStorage，供首页读取
    localStorage.setItem('qc_features', JSON.stringify(config.value.features))
    ElMessage.success('系统设置已保存')
  } catch (e) { ElMessage.error(errorMessage(e, '保存失败')) }
  saving.value = false
}

async function loadAiSettings() {
  await settingsStore.loadDeepSeek()
  aiForm.value.model = settingsStore.deepseek.model || ''
  aiForm.value.base_url = settingsStore.deepseek.base_url || ''
  aiForm.value.api_key = ''
  aiForm.value.preserve_api_key = true
  await settingsStore.loadRewriteRules()
  rules.value = settingsStore.rewriteRules.length
    ? settingsStore.rewriteRules.map(r => ({ source: r.source, target: r.target }))
    : [{ source: '', target: '' }]
}

function addRule() { rules.value.push({ source: '', target: '' }) }
function removeRule(idx) {
  rules.value.splice(idx, 1)
  if (!rules.value.length) rules.value.push({ source: '', target: '' })
}

async function saveAllAiSettings() {
  aiSaving.value = true
  try {
    await settingsStore.saveDeepSeek({
      api_key: aiForm.value.api_key.trim(),
      model: aiForm.value.model.trim(),
      base_url: aiForm.value.base_url.trim(),
      preserve_api_key: true,
    })
    await settingsStore.saveRules(rules.value.filter(r => r.source.trim()))
    ElMessage.success('AI 设置已保存')
  } catch (e) { ElMessage.error(errorMessage(e, '保存失败')) }
  aiSaving.value = false
}

async function testAiConnection() {
  aiTesting.value = true
  try {
    await settingsStore.testConnection()
    ElMessage.success('AI 连接正常')
  } catch (e) { ElMessage.error(errorMessage(e, '测试失败')) }
  aiTesting.value = false
}

function exportRules() {
  const data = JSON.stringify({ rules: rules.value.filter(r => r.source.trim()), version: 1 }, null, 2)
  const blob = new Blob([data], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = '替换规则.json'; a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('已导出')
}

function importRules(e) {
  const f = e.target.files[0]
  if (!f) return
  f.text().then(text => {
    try {
      const data = JSON.parse(text)
      const imported = data.rules || data
      if (Array.isArray(imported) && imported.length) {
        rules.value = imported.map(r => ({ source: r.source || '', target: r.target || '' }))
        ElMessage.success(`已导入 ${imported.length} 条规则`)
      }
    } catch { ElMessage.error('文件格式错误') }
  })
  e.target.value = ''
}

onMounted(() => {
  loadConfig()
  loadAiSettings()
})

defineExpose({ loadConfig, config })
</script>

<template>
  <div>
    <section class="admin-section">
      <h2>系统设置</h2>
      <div class="setting-row">
        <div class="setting-info">
          <span class="setting-label">最大并发任务数</span>
          <span class="setting-hint">同时运行的视频处理任务上限</span>
        </div>
        <input v-model.number="config.max_concurrent_jobs" type="number" min="1" max="20" class="num-input" />
      </div>
      <div class="setting-row">
        <div class="setting-info">
          <span class="setting-label">语音识别设备</span>
          <span class="setting-hint">GPU 速度快 5-10 倍，需要 NVIDIA 显卡</span>
        </div>
        <div class="device-toggle">
          <button class="toggle-btn" :class="{ active: (config.asr_device || 'cpu') === 'cpu' }" @click="config.asr_device = 'cpu'">CPU</button>
          <button class="toggle-btn" :class="{ active: (config.asr_device || 'cpu') === 'cuda' }" @click="config.asr_device = 'cuda'">GPU</button>
        </div>
      </div>
      <div class="setting-row">
        <div class="setting-info">
          <span class="setting-label">功能开关</span>
          <span class="setting-hint">关闭后隐藏入口，并禁止直接调用对应接口</span>
        </div>
      </div>
      <div v-for="(enabled, key) in config.features" :key="key" class="setting-row feature-row">
        <div class="setting-info">
          <span class="setting-label">{{ { video_detect: '视频检测', subtitle_detect: '字幕校对', ai_subtitle: 'AI 字幕校对', subtitle_chars: '字幕字数检测', video_to_srt: '视频转字幕', script_split: '剧本拆分' }[key] || key }}</span>
        </div>
        <label class="toggle">
          <input type="checkbox" v-model="config.features[key]" />
          <span class="toggle-track"><span class="toggle-thumb"></span></span>
        </label>
      </div>
      <button class="save-btn" style="margin-top: 12px;" :disabled="saving" @click="saveConfig">
        {{ saving ? '保存中…' : '保存系统设置' }}
      </button>
    </section>

    <section class="admin-section">
      <h2>AI 配置</h2>
      <div class="ai-form">
        <label class="field">
          <span class="field-label">API Key</span>
          <input v-model="aiForm.api_key" type="password" autocomplete="off"
            :placeholder="settingsStore.deepseek.configured ? settingsStore.deepseek.api_key_masked : 'sk-...'" class="field-input" />
          <span class="field-hint" :class="settingsStore.deepseek.configured ? 'hint-ok' : 'hint-warn'">
            {{ settingsStore.deepseek.configured ? `已配置 ${settingsStore.deepseek.api_key_masked}` : '未配置' }}
          </span>
        </label>
        <label class="field">
          <span class="field-label">模型</span>
          <input v-model="aiForm.model" type="text" placeholder="deepseek-v4-flash" class="field-input" />
        </label>
        <label class="field">
          <span class="field-label">Base URL</span>
          <input v-model="aiForm.base_url" type="text" placeholder="https://api.deepseek.com" class="field-input" />
        </label>

        <h3 class="sub-title">字幕替换规则</h3>
        <p class="section-hint">按顺序替换，支持单字和词组</p>
        <div class="rules-list">
          <div v-for="(rule, idx) in rules" :key="idx" class="rule-row">
            <input v-model="rule.source" placeholder="原文" class="field-input rule-input" />
            <span class="rule-arrow">→</span>
            <input v-model="rule.target" placeholder="替换为" class="field-input rule-input" />
            <button class="rule-del" @click="removeRule(idx)">✕</button>
          </div>
        </div>
        <div class="rules-toolbar">
          <button class="add-rule-btn" @click="addRule">+ 添加规则</button>
          <button class="export-btn" @click="exportRules">导出规则</button>
          <label class="import-btn">
            导入规则
            <input type="file" accept=".json" style="display:none" @change="importRules" />
          </label>
        </div>

        <div class="ai-actions">
          <button class="action-primary" :disabled="aiSaving" @click="saveAllAiSettings">{{ aiSaving ? '保存中…' : '保存全部 AI 设置' }}</button>
          <button class="action-secondary" :disabled="aiTesting" @click="testAiConnection">{{ aiTesting ? '测试中…' : '测试连接' }}</button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.admin-section {
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: var(--card-radius);
  box-shadow: var(--shadow-sm);
  padding: var(--space-card-lg);
  margin-bottom: var(--section-gap);
}
.admin-section h2 {
  margin: 0 0 14px;
  font-size: var(--text-section);
  font-weight: var(--weight-section);
  letter-spacing: -0.2px;
  color: var(--text);
}
.sub-title {
  margin: 16px 0 8px;
  font-size: var(--text-caption);
  font-weight: 700;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.3px;
}
.section-hint { margin: -4px 0 10px; font-size: 11px; color: var(--text-muted); }
.setting-row { display: flex; align-items: center; justify-content: space-between; padding: 8px 0; border-bottom: 1px solid var(--qc-border-subtle); }
.setting-row:last-child { border-bottom: none; }
.feature-row { padding: 6px 0 6px 12px; }
.setting-info { display: flex; flex-direction: column; gap: 2px; }
.setting-label { font-size: 14px; font-weight: 600; color: var(--qc-text); }
.setting-hint { font-size: 11px; color: var(--qc-text-muted); }
.num-input { width: 64px; padding: 6px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 6px; background: var(--qc-raised); color: var(--qc-text); font-size: 14px; font-weight: 700; text-align: center; outline: none; transition: border-color 0.15s; }
.num-input:focus { border-color: var(--qc-amber); }
.toggle { cursor: pointer; }
.toggle input { display: none; }
.toggle-track { display: block; width: 40px; height: 22px; border-radius: 11px; background: var(--qc-border); transition: background 0.2s; position: relative; }
.toggle input:checked + .toggle-track { background: var(--qc-amber); }
.toggle-thumb { position: absolute; top: 3px; left: 3px; width: 16px; height: 16px; border-radius: 50%; background: #fff; transition: transform 0.2s; }
.toggle input:checked + .toggle-track .toggle-thumb { transform: translateX(18px); }
.device-toggle { display: flex; gap: 0; border: 1px solid var(--qc-border-subtle); border-radius: 6px; overflow: hidden; }
.toggle-btn { padding: 6px 16px; border: none; border-radius: 0; background: var(--qc-raised); color: var(--qc-text-muted); font-size: 12px; font-weight: 700; cursor: pointer; transition: all 0.15s; font-family: "SF Mono", "Consolas", monospace; }
.toggle-btn:first-child { border-right: 1px solid var(--qc-border-subtle); }
.toggle-btn.active { background: var(--qc-amber); color: var(--on-primary); }
.toggle-btn:hover:not(.active) { background: var(--qc-border-subtle); color: var(--qc-text-dim); }
.ai-form { display: grid; gap: 10px; }
.field { display: grid; gap: 5px; }
.field-label { font-size: 11px; font-weight: 600; color: var(--qc-text-muted); text-transform: uppercase; letter-spacing: 0.3px; }
.field-input { padding: 8px 12px; border: 1px solid var(--qc-border-subtle); border-radius: 6px; background: var(--qc-raised); color: var(--qc-text); font-size: 13px; outline: none; transition: border-color 0.15s; width: 100%; box-sizing: border-box; }
.field-input:focus { border-color: var(--qc-amber); }
.field-input::placeholder { color: var(--qc-text-muted); }
.field-hint { font-size: 11px; font-weight: 500; }
.hint-ok { color: var(--qc-green); }
.hint-warn { color: var(--qc-text-muted); }
.ai-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 4px; }
.rules-list { display: grid; gap: 5px; margin-bottom: 8px; }
.rule-row { display: grid; grid-template-columns: 1fr 24px 1fr 28px; gap: 5px; align-items: center; }
.rule-input { font-size: 12px; padding: 6px 10px; }
.rule-arrow { text-align: center; color: var(--qc-text-muted); font-size: 12px; }
.rules-toolbar { display: flex; gap: 6px; margin-bottom: 10px; }
.export-btn, .import-btn { padding: 5px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 5px; background: var(--qc-raised); color: var(--qc-text-dim); font-size: 11px; font-weight: 600; cursor: pointer; transition: all 0.15s; }
.export-btn:hover, .import-btn:hover { border-color: var(--qc-border); color: var(--qc-text); }
.action-primary:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }
.action-secondary:hover:not(:disabled) { border-color: var(--qc-amber, #2a6eb4); color: var(--qc-amber, #2a6eb4); background: var(--qc-primary-soft); }
.save-btn:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }
</style>
