<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import AppHeader from '../components/AppHeader.vue'
import AdminUsers from '../components/admin/AdminUsers.vue'
import AdminConfig from '../components/admin/AdminConfig.vue'
import AdminSessions from '../components/admin/AdminSessions.vue'
import AdminCache from '../components/admin/AdminCache.vue'
import AdminScripts from '../components/admin/AdminScripts.vue'
import { authFetch, errorMessage, fetchAdminSessions, fetchPendingScripts, fetchUsers } from '../api'
import { ElMessage } from 'element-plus'

const router = useRouter()

// ── 反馈 ──
const feedbacks = ref([])

async function loadFeedbacks() {
  try {
    const resp = await authFetch('/api/feedback')
    if (resp.ok) feedbacks.value = ((await resp.json()).feedbacks || []).reverse()
  } catch {}
}

async function resolveFeedback(id) {
  try {
    const resp = await authFetch(`/api/feedback/${id}/resolve`, { method: 'POST' })
    if (resp.ok) {
      const fb = feedbacks.value.find(f => f.id === id)
      if (fb) fb.resolved = true
      ElMessage.success('已标记为已处理')
    }
  } catch {}
}

const unresolvedCount = computed(() => feedbacks.value.filter(f => !f.resolved).length)
const pendingScriptCount = ref(0)

async function refreshPendingScriptCount() {
  try {
    const data = await fetchPendingScripts()
    pendingScriptCount.value = data.count ?? data.projects?.length ?? 0
  } catch {}
}

// ── 概览 / 任务监控（tab 容器自身保留的轻量数据）──
const activeSection = ref('overview')
const userCount = ref(0)
const sessionSummary = ref({})
const overviewSessions = ref([])
const devices = ref([])
const overviewLoading = ref(false)

const runningTaskCount = computed(() => (devices.value || [])
  .reduce((total, device) => total + Number(device.running || 0), 0))
const failedTaskCount = computed(() => (devices.value || [])
  .reduce((total, device) => total + Number(device.failed || 0), 0))

async function loadOverview() {
  overviewLoading.value = true
  try {
    const [users, sessions, configResp] = await Promise.all([
      fetchUsers().catch(() => []),
      fetchAdminSessions({ status: 'online', page_size: 5 }).catch(() => ({ summary: {}, sessions: [] })),
      authFetch('/api/admin/config').then(r => (r.ok ? r.json() : { devices: [] })).catch(() => ({ devices: [] })),
    ])
    userCount.value = users.length || 0
    sessionSummary.value = sessions.summary || {}
    overviewSessions.value = sessions.sessions || []
    devices.value = configResp.devices || []
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载概览失败'))
  } finally {
    overviewLoading.value = false
  }
}

async function loadDevices() {
  try {
    const resp = await authFetch('/api/admin/config')
    if (resp.ok) {
      const data = await resp.json()
      devices.value = data.devices || []
    }
  } catch {}
}

function onSessionSummary(summary) {
  sessionSummary.value = summary || {}
}

function activateSection(section) {
  if (section === 'overview') {
    loadOverview()
  } else if (section === 'tasks') {
    loadDevices()
  } else if (section === 'feedback') {
    loadFeedbacks()
  } else if (section === 'scripts') {
    refreshPendingScriptCount()
  }
  // 其余分区由对应子组件在挂载时自行加载
}

function formatTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  return `${d.getMonth()+1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2,'0')}`
}

watch(activeSection, activateSection)

onMounted(() => {
  activateSection(activeSection.value)
  refreshPendingScriptCount()
})
</script>

<template>
  <div class="page-shell">
    <AppHeader>
      <template #nav>
        <button class="back-btn" @click="router.push('/')"><span>←</span> 首页 <span class="crumb-sep">/</span> <span class="crumb-current">后台管理</span></button>
      </template>
    </AppHeader>

    <main class="page-main">
      <div class="admin-workspace">
        <aside class="admin-sidebar">
          <div class="sidebar-title">管理中心</div>
          <button class="sidebar-nav" :class="{ active: activeSection === 'overview' }" @click="activeSection = 'overview'">概览</button>
          <button class="sidebar-nav" :class="{ active: activeSection === 'sessions' }" @click="activeSection = 'sessions'">
            在线会话 <span v-if="sessionSummary?.online_count" class="nav-badge">{{ sessionSummary.online_count }}</span>
          </button>
          <button class="sidebar-nav" :class="{ active: activeSection === 'users' }" @click="activeSection = 'users'">用户管理</button>
          <button class="sidebar-nav" :class="{ active: activeSection === 'scripts' }" @click="activeSection = 'scripts'">
            剧本审核 <span v-if="pendingScriptCount" class="nav-badge">{{ pendingScriptCount }}</span>
          </button>
          <button class="sidebar-nav" :class="{ active: activeSection === 'config' }" @click="activeSection = 'config'">系统配置</button>
          <button class="sidebar-nav" :class="{ active: activeSection === 'tasks' }" @click="activeSection = 'tasks'">任务监控</button>
          <button class="sidebar-nav" :class="{ active: activeSection === 'cache' }" @click="activeSection = 'cache'">缓存管理</button>
          <button class="sidebar-nav" :class="{ active: activeSection === 'feedback' }" @click="activeSection = 'feedback'">
            用户反馈 <span v-if="unresolvedCount" class="nav-badge">{{ unresolvedCount }}</span>
          </button>
        </aside>

        <div class="admin-content">
          <header class="admin-heading">
            <div>
              <h1 class="page-title">后台管理</h1>
              <p>统一管理用户、剧本审核、在线会话与处理任务。</p>
            </div>
            <button v-if="activeSection === 'overview'" class="refresh-btn" :disabled="overviewLoading" @click="loadOverview">{{ overviewLoading ? '刷新中…' : '立即刷新' }}</button>
          </header>

          <!-- 概览 -->
          <section v-if="activeSection === 'overview'" class="overview-grid">
            <article class="metric-card"><span>用户数量</span><strong>{{ userCount }}</strong><small>已创建账户</small></article>
            <article class="metric-card accent"><span>在线会话</span><strong>{{ sessionSummary?.online_count || 0 }}</strong><small>每 5 秒更新</small></article>
            <article class="metric-card"><span>运行任务</span><strong>{{ runningTaskCount }}</strong><small>当前设备汇总</small></article>
            <article class="metric-card danger"><span>失败任务</span><strong>{{ failedTaskCount }}</strong><small>当前设备汇总</small></article>
            <section class="admin-section overview-sessions">
              <div class="section-title-row"><h2>在线会话快照</h2><button class="text-btn" @click="activeSection = 'sessions'">查看全部</button></div>
              <div v-if="!overviewSessions.length" class="empty-feedback">当前没有在线浏览器会话</div>
              <div v-else class="snapshot-list">
                <div v-for="session in overviewSessions.slice(0, 5)" :key="session.id" class="snapshot-row">
                  <span class="online-dot"></span><strong>{{ session.username }}</strong><span>{{ session.browser }} · {{ session.platform || '未知系统' }}</span><span>{{ session.ip_address || '—' }}</span><time>{{ formatTime(session.last_seen_at) }}</time>
                </div>
              </div>
            </section>
          </section>

          <!-- 在线会话 -->
          <AdminSessions v-if="activeSection === 'sessions'" @summary="onSessionSummary" />

          <!-- 用户管理 -->
          <AdminUsers v-if="activeSection === 'users'" />

          <!-- 剧本审核 -->
          <AdminScripts v-if="activeSection === 'scripts'" @count-change="pendingScriptCount = $event" />

          <!-- 系统配置 -->
          <AdminConfig v-if="activeSection === 'config'" />

          <!-- 任务监控：接入设备 -->
          <section v-if="activeSection === 'tasks'" class="admin-section">
            <h2>接入设备</h2>
            <div v-if="!devices.length" class="empty-feedback">暂时没有可展示的任务设备记录</div>
            <div v-else class="device-table">
              <div class="device-header">
                <span>用户</span><span>设备</span><span>IP</span><span>总任务</span><span>运行中</span><span>完成</span><span>失败</span>
              </div>
              <div v-for="d in devices" :key="`${d.user_id}-${d.device}-${d.client_ip}`" class="device-row">
                <span class="device-user">{{ d.user_id || '—' }}</span>
                <span class="device-name">{{ d.device }}</span>
                <span class="device-ip">{{ d.client_ip || '—' }}</span>
                <span>{{ d.total }}</span>
                <span class="val-amber">{{ d.running }}</span>
                <span class="val-green">{{ d.completed }}</span>
                <span class="val-red">{{ d.failed }}</span>
              </div>
            </div>
          </section>

          <!-- 缓存管理 -->
          <AdminCache v-if="activeSection === 'cache'" />

          <!-- 反馈意见 -->
          <section v-if="activeSection === 'feedback'" class="admin-section feedback-section">
            <h2>反馈意见 <span class="fb-count" v-if="unresolvedCount">{{ unresolvedCount }}</span></h2>
            <div v-if="!feedbacks.length" class="empty-feedback">暂无反馈</div>
            <div v-else class="fb-list">
              <div v-for="fb in feedbacks" :key="fb.id" class="fb-item" :class="{ resolved: fb.resolved }">
                <div v-if="fb.name || fb.contact" class="fb-contact">
                  <span v-if="fb.name" class="fb-name">{{ fb.name }}</span>
                  <span v-if="fb.contact" class="fb-contact-info">{{ fb.contact }}</span>
                </div>
                <p class="fb-msg">{{ fb.message }}</p>
                <div class="fb-meta">
                  <span class="fb-device">{{ fb.device || '未知' }}</span>
                  <span class="fb-ip">{{ fb.ip || '' }}</span>
                  <span class="fb-time">{{ fb.time }}</span>
                  <button v-if="!fb.resolved" class="fb-resolve-btn" @click="resolveFeedback(fb.id)">标记已处理</button>
                  <span v-else class="fb-resolved-tag">✓ 已处理</span>
                </div>
              </div>
            </div>
          </section>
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
  max-width: var(--layout-max);
  margin: 0 auto;
  padding: var(--section-gap) 24px 40px;
  box-sizing: border-box;
}

.crumb-sep { color: var(--text-muted); opacity: 0.7; margin: 0 2px; }
.crumb-current { color: var(--text); }

.admin-workspace { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: var(--section-gap); align-items: start; }
.admin-sidebar {
  position: sticky;
  top: 88px;
  display: grid;
  gap: 4px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--card-radius);
  background: var(--card-bg);
  box-shadow: var(--shadow-sm);
}
.sidebar-title {
  padding: 4px 8px 10px;
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.sidebar-nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 38px;
  padding: 8px 12px;
  border: 0;
  border-radius: var(--btn-radius);
  background: transparent;
  color: var(--text-secondary);
  text-align: left;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color var(--ease), color var(--ease);
}
.sidebar-nav:hover { background: var(--bg-subtle); color: var(--text); }
.sidebar-nav.active {
  background: var(--primary-soft);
  color: var(--primary);
}
.nav-badge {
  min-width: 18px;
  padding: 1px 6px;
  border-radius: var(--chip-radius);
  background: var(--primary);
  color: var(--on-primary);
  font-size: 10px;
  text-align: center;
}
.admin-content { min-width: 0; }
.admin-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: var(--section-gap);
}
.admin-heading p { margin: 6px 0 0; color: var(--text-muted); font-size: var(--text-body); }
.page-title {
  margin: 0;
  font-size: var(--text-page);
  font-weight: var(--weight-page);
  letter-spacing: -0.3px;
  color: var(--text);
}
.refresh-btn, .text-btn {
  border: 1px solid var(--qc-border-subtle, #e5e7eb);
  border-radius: 8px;
  background: var(--qc-raised, #fff);
  color: var(--qc-text-dim, #6b7280);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--ease);
}
.refresh-btn:hover:not(:disabled), .text-btn:hover {
  border-color: var(--primary);
  color: var(--primary);
  background: var(--primary-soft);
}
.overview-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-2); }
.metric-card {
  display: grid;
  gap: 6px;
  min-height: 112px;
  padding: var(--space-card);
  border: 1px solid var(--border);
  border-radius: var(--card-radius);
  background: var(--card-bg);
  box-shadow: var(--shadow-sm);
  transition: transform var(--ease), box-shadow var(--ease), border-color var(--ease);
}
.metric-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-md);
  border-color: color-mix(in srgb, var(--primary) 30%, var(--border));
}
.metric-card span, .metric-card small { color: var(--text-muted); font-size: var(--text-caption); }
.metric-card strong {
  color: var(--text);
  font-size: 28px;
  line-height: 1.1;
  letter-spacing: -0.5px;
}
.metric-card.accent strong { color: var(--success); }
.metric-card.danger strong { color: var(--error); }
.overview-sessions { grid-column: 1 / -1; margin-bottom: 0; }
.section-title-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.snapshot-list { display: grid; gap: 1px; }
.snapshot-row {
  display: grid;
  grid-template-columns: 10px 120px minmax(0, 1fr) 130px 100px;
  gap: 8px;
  align-items: center;
  min-height: 40px;
  border-top: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-size: var(--text-caption);
}
.snapshot-row strong { color: var(--text); }
.snapshot-row time { color: var(--text-muted); font-size: 11px; }
.online-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--success);
  box-shadow: 0 0 0 3px var(--success-soft);
}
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
.empty-feedback { color: var(--qc-text-muted); font-size: 13px; padding: 12px 0; }
.device-table { font-size: 12px; }
.device-header, .device-row { display: grid; grid-template-columns: 80px 1fr 1fr 60px 60px 60px 60px; gap: 8px; padding: 8px 0; align-items: center; }
.device-header { font-size: 10px; font-weight: 700; color: var(--qc-text-muted); text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid var(--qc-border-subtle); }
.device-row { border-bottom: 1px solid var(--qc-border-subtle); color: var(--qc-text-dim); }
.device-row:last-child { border-bottom: none; }
.device-user { font-weight: 600; color: var(--qc-amber); font-size: 11px; }
.device-name { font-weight: 600; color: var(--qc-text); }
.device-ip { font-family: "SF Mono", "Consolas", monospace; font-size: 11px; }
.val-amber { color: var(--qc-amber); font-weight: 600; }
.val-green { color: var(--qc-green); font-weight: 600; }
.val-red { color: var(--qc-red); font-weight: 600; }
.feedback-section { margin-top: 8px; }
.fb-count { font-size: 11px; font-weight: 700; color: var(--qc-amber); background: var(--qc-amber-dim); padding: 1px 7px; border-radius: 100px; margin-left: 6px; }
.fb-list { display: grid; gap: 8px; max-height: 400px; overflow-y: auto; }
.fb-item { padding: 12px; border: 1px solid var(--qc-border-subtle); border-radius: 8px; background: var(--qc-raised); transition: opacity 0.2s; }
.fb-item.resolved { opacity: 0.5; }
.fb-contact { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
.fb-name { font-size: 13px; font-weight: 700; color: var(--qc-text); }
.fb-contact-info { font-size: 12px; color: var(--qc-amber); font-family: "SF Mono", "Consolas", monospace; }
.fb-msg { margin: 0 0 8px; font-size: 13px; color: var(--qc-text); line-height: 1.6; white-space: pre-wrap; }
.fb-meta { display: flex; align-items: center; gap: 10px; font-size: 11px; color: var(--qc-text-muted); }
.fb-device { font-weight: 600; color: var(--qc-text-dim); background: var(--qc-border-subtle); padding: 1px 6px; border-radius: 3px; }
.fb-ip { font-family: "SF Mono", "Consolas", monospace; }
.fb-time { margin-left: auto; }
.fb-resolved-tag { font-size: 11px; color: var(--qc-green); font-weight: 600; }

@media (max-width: 900px) {
  .admin-workspace { grid-template-columns: 1fr; }
  .admin-sidebar { position: static; grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .sidebar-title { grid-column: 1 / -1; }
  .overview-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 700px) {
  .page-main { padding: 12px 14px 28px; }
  .admin-heading { align-items: stretch; flex-direction: column; }
  .admin-sidebar { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .overview-grid { grid-template-columns: 1fr; }
  .snapshot-row { grid-template-columns: 10px 1fr auto; }
  .snapshot-row span:nth-of-type(2), .snapshot-row time { display: none; }
}
</style>
