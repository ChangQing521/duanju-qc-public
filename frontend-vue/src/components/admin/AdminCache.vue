<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { cleanupAdminCache, errorMessage, fetchAdminCacheFiles, fetchAdminCacheSummary, migrateAdminModelscopeCache, saveAdminCacheConfig } from '../../api'

const cacheSummary = ref({ roots: [], config: { enabled: true, interval_hours: 24, retention_days: 7, roots: {} } })
const cacheFiles = ref([])
const selectedCacheRoot = ref('temp')
const cacheLoading = ref(false)
const cacheSaving = ref(false)
const cacheCleaning = ref(false)

function formatCacheBytes(bytes) {
  const value = Number(bytes || 0)
  if (value < 1024) return `${value} B`
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`
  if (value < 1024 ** 3) return `${(value / 1024 ** 2).toFixed(1)} MB`
  return `${(value / 1024 ** 3).toFixed(2)} GB`
}

function formatCacheTime(timestamp) {
  if (!timestamp) return '—'
  return new Date(Number(timestamp) * 1000).toLocaleString()
}

async function loadCacheFiles() {
  if (!selectedCacheRoot.value) return
  cacheLoading.value = true
  try {
    const data = await fetchAdminCacheFiles(selectedCacheRoot.value, { page: 1, page_size: 100 })
    cacheFiles.value = data.files || []
  } catch (error) {
    ElMessage.error(errorMessage(error, '加载缓存文件失败'))
  } finally { cacheLoading.value = false }
}

async function loadCacheSummary() {
  try {
    const data = await fetchAdminCacheSummary()
    cacheSummary.value = data
    cacheSummary.value.config = { enabled: true, interval_hours: 24, retention_days: 7, roots: {}, ...(data.config || {}) }
    if (!cacheSummary.value.roots.some(root => root.key === selectedCacheRoot.value)) {
      selectedCacheRoot.value = cacheSummary.value.roots[0]?.key || ''
    }
    await loadCacheFiles()
  } catch (error) {
    ElMessage.error(errorMessage(error, '加载缓存概览失败'))
  }
}

async function saveCacheSettings() {
  cacheSaving.value = true
  try {
    cacheSummary.value.config = await saveAdminCacheConfig(cacheSummary.value.config)
    ElMessage.success('缓存清理设置已保存')
  } catch (error) {
    ElMessage.error(errorMessage(error, '保存缓存设置失败'))
  } finally { cacheSaving.value = false }
}

async function cleanupCaches(includeManual = false) {
  if (includeManual && !confirm('手动清理可能删除模型文件，后续使用时需要重新下载。确定继续吗？')) return
  cacheCleaning.value = true
  try {
    const roots = includeManual
      ? [selectedCacheRoot.value]
      : Object.entries(cacheSummary.value.config.roots || {}).filter(([, enabled]) => enabled).map(([key]) => key)
    const result = await cleanupAdminCache({ roots, retention_days: cacheSummary.value.config.retention_days, include_manual: includeManual })
    ElMessage.success(`已清理 ${result.deleted_files || 0} 个文件（${formatCacheBytes(result.deleted_bytes || 0)}）`)
    await loadCacheSummary()
  } catch (error) {
    ElMessage.error(errorMessage(error, '清理缓存失败'))
  } finally { cacheCleaning.value = false }
}

async function migrateModelscopeCache() {
  if (!confirm('只会迁移识别到的 C 盘 ModelScope 缓存，目标文件冲突时保留原文件。确定继续吗？')) return
  cacheCleaning.value = true
  try {
    const result = await migrateAdminModelscopeCache()
    ElMessage.success(`${result.message}：${result.moved_files || 0} 个文件`)
    await loadCacheSummary()
  } catch (error) {
    ElMessage.error(errorMessage(error, '迁移缓存失败'))
  } finally { cacheCleaning.value = false }
}

onMounted(loadCacheSummary)

defineExpose({ loadCacheSummary })
</script>

<template>
  <section class="admin-section cache-section">
    <div class="section-title-row">
      <div>
        <h2>缓存管理</h2>
        <p class="section-hint">只管理项目缓存和明确识别的旧 ModelScope 缓存，不会扫描或清理系统临时目录。</p>
      </div>
      <button class="refresh-btn" :disabled="cacheLoading" @click="loadCacheSummary">刷新</button>
    </div>
    <div class="cache-settings-grid">
      <label class="cache-setting"><span>启用定期清理</span><input v-model="cacheSummary.config.enabled" type="checkbox" /></label>
      <label class="cache-setting"><span>清理间隔（小时）</span><input v-model.number="cacheSummary.config.interval_hours" class="num-input" type="number" min="1" max="720" /></label>
      <label class="cache-setting"><span>保留时间（天）</span><input v-model.number="cacheSummary.config.retention_days" class="num-input" type="number" min="0" max="3650" /></label>
      <button class="action-primary" :disabled="cacheSaving" @click="saveCacheSettings">{{ cacheSaving ? '保存中…' : '保存清理设置' }}</button>
    </div>
    <div class="cache-root-grid">
      <button v-for="root in cacheSummary.roots" :key="root.key" class="cache-root-card" :class="{ active: selectedCacheRoot === root.key }" @click="selectedCacheRoot = root.key; loadCacheFiles()">
        <span class="cache-root-name">{{ root.label }}</span><strong>{{ formatCacheBytes(root.size_bytes) }}</strong><small>{{ root.file_count }} 个文件 · {{ root.cleanup_policy === 'never' ? '不自动清理' : root.cleanup_policy === 'manual' ? '仅手动清理' : '可定期清理' }}</small>
      </button>
    </div>
    <div class="cache-files-toolbar">
      <div><b>{{ cacheSummary.roots.find(root => root.key === selectedCacheRoot)?.label || '缓存文件' }}</b><span class="section-hint">{{ cacheSummary.roots.find(root => root.key === selectedCacheRoot)?.path }}</span></div>
      <div class="cache-actions"><button class="action-secondary" :disabled="cacheCleaning" @click="cleanupCaches(false)">按计划清理</button><button class="action-secondary" :disabled="cacheCleaning" @click="cleanupCaches(true)">清理当前目录</button><button v-if="selectedCacheRoot === 'legacy_modelscope'" class="action-secondary" :disabled="cacheCleaning" @click="migrateModelscopeCache">迁移到项目目录</button></div>
    </div>
    <div v-if="cacheLoading" class="empty-feedback">正在加载缓存文件…</div>
    <div v-else-if="!cacheFiles.length" class="empty-feedback">当前目录没有文件</div>
    <div v-else class="cache-file-table">
      <div class="cache-file-row cache-file-header"><span>文件</span><span>大小</span><span>修改时间</span></div>
      <div v-for="file in cacheFiles" :key="file.relative_path" class="cache-file-row"><span class="cache-file-name" :title="file.relative_path">{{ file.relative_path }}</span><span>{{ formatCacheBytes(file.size_bytes) }}</span><time>{{ formatCacheTime(file.modified_at) }}</time></div>
    </div>
  </section>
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
.section-title-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.section-hint { margin: -4px 0 10px; font-size: 11px; color: var(--text-muted); }
.refresh-btn:hover:not(:disabled) {
  border-color: var(--primary);
  color: var(--primary);
  background: var(--primary-soft);
}
.num-input { width: 64px; padding: 6px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 6px; background: var(--qc-raised); color: var(--qc-text); font-size: 14px; font-weight: 700; text-align: center; outline: none; transition: border-color 0.15s; }
.num-input:focus { border-color: var(--qc-amber); }
.action-primary:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }
.action-secondary:hover:not(:disabled) { border-color: var(--qc-amber, #2a6eb4); color: var(--qc-amber, #2a6eb4); background: var(--qc-primary-soft); }
.empty-feedback { color: var(--qc-text-muted); font-size: 13px; padding: 12px 0; }
.cache-settings-grid { display: grid; grid-template-columns: minmax(180px, 1fr) 160px 160px auto; gap: 10px; align-items: end; margin-bottom: 16px; }
.cache-setting { display: grid; gap: 5px; color: var(--qc-text-muted); font-size: 11px; font-weight: 600; }
.cache-setting input[type='checkbox'] { width: 18px; height: 18px; accent-color: var(--qc-amber); }
.cache-root-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 8px; margin-bottom: 18px; }
.cache-root-card { display: grid; gap: 4px; padding: 11px 12px; border: 1px solid var(--qc-border-subtle); border-radius: 8px; background: var(--qc-raised); color: var(--qc-text-dim); text-align: left; cursor: pointer; }
.cache-root-card:hover,.cache-root-card.active { border-color: var(--qc-amber); background: var(--qc-amber-dim); }
.cache-root-name { overflow: hidden; color: var(--qc-text); font-size: 12px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.cache-root-card strong { color: var(--qc-amber); font-size: 17px; }
.cache-root-card small { color: var(--qc-text-muted); font-size: 10px; }
.cache-files-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 0; border-top: 1px solid var(--qc-border-subtle); }
.cache-files-toolbar > div:first-child { display: grid; gap: 4px; min-width: 0; }
.cache-files-toolbar .section-hint { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cache-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.cache-actions .action-secondary { padding: 7px 10px; font-size: 11px; }
.cache-file-table { display: grid; max-height: 410px; overflow: auto; }
.cache-file-row { display: grid; grid-template-columns: minmax(0, 1fr) 110px 175px; gap: 10px; align-items: center; padding: 8px 4px; border-bottom: 1px solid var(--qc-border-subtle); color: var(--qc-text-dim); font-size: 11px; }
.cache-file-header { position: sticky; top: 0; color: var(--qc-text-muted); background: var(--qc-surface); font-weight: 700; }
.cache-file-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 700px) {
  .cache-settings-grid { grid-template-columns: 1fr 1fr; }
  .cache-settings-grid .action-primary { grid-column: 1 / -1; }
  .cache-files-toolbar { align-items: stretch; flex-direction: column; }
  .cache-file-row { grid-template-columns: minmax(0, 1fr) 80px; }
  .cache-file-row time { display: none; }
}
</style>
