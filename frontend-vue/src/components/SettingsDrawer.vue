<script setup>
import { ref, watch } from 'vue'
import { useSettingsStore } from '../stores/settings'
import { errorMessage } from '../api'
import { ElMessage } from 'element-plus'

const props = defineProps({ modelValue: Boolean })
const emit = defineEmits(['update:modelValue'])
const settingsStore = useSettingsStore()

const form = ref({ api_key: '', model: '', base_url: '', preserve_api_key: true })
const rules = ref([{ source: '', target: '' }])
const testing = ref(false)
const saving = ref(false)

watch(() => props.modelValue, async (visible) => {
  if (visible) {
    // 每次打开时重新加载最新设置
    await settingsStore.loadDeepSeek()
    form.value.model = settingsStore.deepseek.model || ''
    form.value.base_url = settingsStore.deepseek.base_url || ''
    form.value.api_key = ''
    form.value.preserve_api_key = true
    loadRules()
  }
})

async function loadRules() {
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

async function handleSave() {
  saving.value = true
  try {
    await settingsStore.saveDeepSeek({
      api_key: form.value.api_key.trim(),
      model: form.value.model.trim(),
      base_url: form.value.base_url.trim(),
      preserve_api_key: true,
    })
    await settingsStore.saveRules(rules.value.filter(r => r.source.trim()))
    ElMessage.success('设置已保存')
  } catch (e) { ElMessage.error(errorMessage(e, '保存失败')) }
  finally { saving.value = false }
}

async function handleTest() {
  testing.value = true
  try {
    await settingsStore.testConnection()
    ElMessage.success('AI 连接正常')
  } catch (e) { ElMessage.error(`测试失败：${e.message}`) }
  finally { testing.value = false }
}
</script>

<template>
  <el-drawer :model-value="modelValue" @update:model-value="emit('update:modelValue', $event)" title="设置" direction="rtl" size="400px">
    <div class="settings-form">
      <div class="section-title">AI 配置</div>

      <label class="field">
        <span class="field-label">API Key</span>
        <input v-model="form.api_key" type="password" autocomplete="off" :placeholder="settingsStore.deepseek.configured ? settingsStore.deepseek.api_key_masked : 'sk-...'" class="field-input" />
        <span class="field-hint" :class="settingsStore.deepseek.configured ? 'hint-ok' : 'hint-warn'">
          {{ settingsStore.deepseek.configured ? `已配置 ${settingsStore.deepseek.api_key_masked}` : '未配置' }}
        </span>
      </label>

      <label class="field">
        <span class="field-label">模型</span>
        <input v-model="form.model" type="text" placeholder="deepseek-v4-flash" class="field-input" />
      </label>

      <label class="field">
        <span class="field-label">Base URL</span>
        <input v-model="form.base_url" type="text" placeholder="https://api.deepseek.com" class="field-input" />
      </label>

      <div class="divider"></div>

      <div class="section-title">字幕替换规则</div>
      <p class="section-hint">按顺序替换，支持单字和词组</p>

      <div class="rules-list">
        <div v-for="(rule, idx) in rules" :key="idx" class="rule-row">
          <input v-model="rule.source" placeholder="原文" class="field-input rule-input" />
          <span class="rule-arrow">→</span>
          <input v-model="rule.target" placeholder="替换为" class="field-input rule-input" />
          <button class="rule-del" @click="removeRule(idx)">✕</button>
        </div>
      </div>

      <button class="add-btn" @click="addRule">+ 添加规则</button>

      <div class="actions">
        <button class="action-primary" :disabled="saving" @click="handleSave">{{ saving ? '保存中…' : '保存设置' }}</button>
        <button class="action-secondary" :disabled="testing" @click="handleTest">{{ testing ? '测试中…' : '测试连接' }}</button>
      </div>
    </div>
  </el-drawer>
</template>

<style scoped>
.settings-form {
  display: grid;
  gap: 12px;
}

.section-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--qc-text-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.section-hint {
  margin: -6px 0 0;
  font-size: 11px;
  color: var(--qc-text-muted);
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
  width: 100%;
  box-sizing: border-box;
}
.field-input:focus { border-color: var(--qc-amber); }
.field-input::placeholder { color: var(--qc-text-muted); }

.field-hint {
  font-size: 11px;
  font-weight: 500;
}
.hint-ok { color: var(--qc-green); }
.hint-warn { color: var(--qc-text-muted); }

.divider {
  height: 1px;
  background: var(--qc-border-subtle);
  margin: 4px 0;
}

.rules-list { display: grid; gap: 6px; }
.rule-row {
  display: grid;
  grid-template-columns: 1fr 24px 1fr 28px;
  gap: 6px;
  align-items: center;
}
.rule-input { font-size: 12px; padding: 6px 10px; }
.rule-arrow {
  text-align: center;
  color: var(--qc-text-muted);
  font-size: 12px;
}

.actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}
.action-primary:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }
.action-secondary:hover:not(:disabled) { border-color: var(--qc-amber, #2a6eb4); color: var(--qc-amber, #2a6eb4); background: var(--qc-primary-soft); }
</style>
