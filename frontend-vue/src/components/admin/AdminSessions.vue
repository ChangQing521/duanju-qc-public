<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage, fetchAdminSessions } from '../../api'

const emit = defineEmits(['summary'])

const sessionTab = ref('online')
const sessionData = ref({ summary: {}, sessions: [], pagination: {} })
const sessionLoading = ref(false)
const sessionFilters = ref({ username: '', query: '' })
let sessionTimer = null

async function loadSessions() {
  sessionLoading.value = true
  try {
    sessionData.value = await fetchAdminSessions({
      status: sessionTab.value === 'online' ? 'online' : 'all',
      username: sessionFilters.value.username.trim(),
      query: sessionFilters.value.query.trim(),
      page_size: sessionTab.value === 'online' ? 100 : 50,
    })
    emit('summary', sessionData.value.summary || {})
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载会话记录失败'))
  } finally {
    sessionLoading.value = false
  }
}

function stopSessionPolling() {
  if (sessionTimer !== null) window.clearInterval(sessionTimer)
  sessionTimer = null
}

function startSessionPolling() {
  stopSessionPolling()
  loadSessions()
  sessionTimer = window.setInterval(loadSessions, 5_000)
}

function formatSessionStatus(status) {
  return { online: '在线', offline: '已离线', expired: '已过期' }[status] || status
}

function formatDuration(session) {
  const end = session.logout_at || session.last_seen_at
  if (!session.login_at || !end) return '—'
  const seconds = Math.max(0, Math.floor(end - session.login_at))
  const minutes = Math.floor(seconds / 60)
  if (minutes < 1) return `${seconds} 秒`
  if (minutes < 60) return `${minutes} 分钟`
  return `${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分`
}

function formatTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  return `${d.getMonth()+1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2,'0')}`
}

watch(sessionTab, loadSessions)

onMounted(startSessionPolling)
onBeforeUnmount(stopSessionPolling)

defineExpose({ loadSessions, startSessionPolling, stopSessionPolling, sessionData })
</script>

<template>
  <section class="admin-section">
    <div class="section-title-row">
      <div>
        <h2>浏览器在线会话</h2>
        <p class="section-hint">在线状态由浏览器心跳维护；离线和过期记录保留 30 天。</p>
      </div>
      <span class="last-updated">{{ sessionData.summary?.last_updated_at ? `更新于 ${formatTime(sessionData.summary.last_updated_at)}` : '' }}</span>
    </div>
    <div class="session-toolbar">
      <div class="tab-group">
        <button :class="{ active: sessionTab === 'online' }" @click="sessionTab = 'online'">当前在线</button>
        <button :class="{ active: sessionTab === 'history' }" @click="sessionTab = 'history'">登录历史</button>
      </div>
      <input v-model="sessionFilters.username" class="field-input session-filter" placeholder="精确用户名" @keyup.enter="loadSessions" />
      <input v-model="sessionFilters.query" class="field-input session-filter" placeholder="IP、浏览器或系统" @keyup.enter="loadSessions" />
      <button class="action-secondary session-search" @click="loadSessions">查询</button>
    </div>
    <div v-if="sessionLoading && !sessionData.sessions?.length" class="empty-feedback">正在加载会话…</div>
    <div v-else-if="!sessionData.sessions?.length" class="empty-feedback">没有符合条件的会话记录</div>
    <div v-else class="session-table">
      <div class="session-row session-header"><span>用户</span><span>浏览器 / 系统</span><span>IP 地址</span><span>登录时间</span><span>时长</span><span>状态</span></div>
      <div v-for="session in sessionData.sessions" :key="session.id" class="session-row">
        <strong>{{ session.username }}</strong><span>{{ session.browser }}<small>{{ session.platform || '未知系统' }}</small></span><span class="device-ip">{{ session.ip_address || '—' }}</span><time>{{ formatTime(session.login_at) }}</time><span>{{ formatDuration(session) }}</span><span class="session-status" :class="session.status">{{ formatSessionStatus(session.status) }}</span>
      </div>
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
.last-updated { color: var(--text-muted); font-size: 11px; white-space: nowrap; }
.session-toolbar { display: flex; align-items: center; gap: 8px; margin: 12px 0; flex-wrap: wrap; }
.tab-group {
  display: flex;
  border: 1px solid var(--border);
  border-radius: var(--btn-radius);
  overflow: hidden;
}
.tab-group button {
  padding: 7px 12px;
  border: 0;
  border-right: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-muted);
  font: inherit;
  font-size: var(--text-caption);
  cursor: pointer;
  transition: all var(--ease);
}
.tab-group button:last-child { border-right: 0; }
.tab-group button:hover:not(.active) { color: var(--text-secondary); }
.tab-group button.active {
  background: var(--primary);
  color: var(--on-primary);
  font-weight: 700;
}
.field-input { padding: 8px 12px; border: 1px solid var(--qc-border-subtle); border-radius: 6px; background: var(--qc-raised); color: var(--qc-text); font-size: 13px; outline: none; transition: border-color 0.15s; width: 100%; box-sizing: border-box; }
.field-input:focus { border-color: var(--qc-amber); }
.session-filter { width: 160px; padding: 7px 9px; font-size: var(--text-caption); }
.action-secondary:hover:not(:disabled) { border-color: var(--qc-amber, #2a6eb4); color: var(--qc-amber, #2a6eb4); background: var(--qc-primary-soft); }
.session-search { padding: 7px 10px; font-size: var(--text-caption); }
.session-table {
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--card-radius);
}
.session-row {
  display: grid;
  grid-template-columns: 110px minmax(150px, 1.4fr) 120px 120px 90px 70px;
  gap: 10px;
  align-items: center;
  min-width: 710px;
  padding: 10px 14px;
  border-top: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-size: var(--text-caption);
}
.session-row:first-child { border-top: none; }
.session-header {
  color: var(--text-muted);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: .05em;
  text-transform: uppercase;
  background: var(--bg-subtle);
}
.session-row:nth-child(even):not(.session-header) {
  background: color-mix(in srgb, var(--bg-subtle) 55%, transparent);
}
.session-row strong { color: var(--text); }
.session-row small { display: block; margin-top: 2px; color: var(--text-muted); font-size: 10px; }
.session-status {
  width: fit-content;
  padding: 2px 8px;
  border-radius: var(--chip-radius);
  background: var(--bg-muted);
  color: var(--text-muted);
  font-size: 10px;
  font-weight: 700;
}
.session-status.online { background: var(--success-soft); color: var(--success); }
.session-status.offline { background: var(--warning-soft); color: var(--warning); }
.device-ip { font-family: "SF Mono", "Consolas", monospace; font-size: 11px; }
.empty-feedback { color: var(--qc-text-muted); font-size: 13px; padding: 12px 0; }
@media (max-width: 700px) {
  .session-filter { width: calc(50% - 4px); box-sizing: border-box; }
}
</style>
