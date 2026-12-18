<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { authFetch, deleteUser, errorMessage, fetchUsers } from '../../api'

const users = ref([])
const selectedUser = ref(null)
const userJobs = ref([])
const loadingJobs = ref(false)
const newUsername = ref('')
const newPassword = ref('')
const creatingUser = ref(false)
const resetTarget = ref('')
const resetPassword = ref('')

// 批量创建用户（默认密码留空，由管理员显式填写）
const batchUsernames = ref('')
const batchPassword = ref('')
const batchCreating = ref(false)

async function loadUsers() {
  try {
    users.value = await fetchUsers()
  } catch {}
}

async function selectUser(user) {
  selectedUser.value = user
  loadingJobs.value = true
  userJobs.value = []
  try {
    const resp = await authFetch(`/api/admin/users/${encodeURIComponent(user.username)}/jobs`)
    if (resp.ok) { userJobs.value = (await resp.json()).jobs || [] }
  } catch {}
  loadingJobs.value = false
}

async function handleCreateUser() {
  if (!newUsername.value.trim() || newPassword.value.length < 6) return
  creatingUser.value = true
  try {
    const resp = await authFetch('/api/admin/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: newUsername.value.trim(), password: newPassword.value }),
    })
    if (!resp.ok) { throw new Error((await resp.json().catch(()=>({detail:'创建失败'}))).detail) }
    ElMessage.success(`用户「${newUsername.value.trim()}」创建成功`)
    newUsername.value = ''; newPassword.value = ''
    loadUsers()
  } catch (e) { ElMessage.error(errorMessage(e, '创建失败')) }
  finally { creatingUser.value = false }
}

async function handleDeleteUser(username) {
  if (!confirm(`确定删除用户「${username}」？`)) return
  try {
    await deleteUser(username)
    ElMessage.success('已删除')
    if (selectedUser.value?.username === username) { selectedUser.value = null; userJobs.value = [] }
    loadUsers()
  } catch (e) { ElMessage.error(errorMessage(e, '删除失败')) }
}

async function handleResetPassword() {
  if (!resetTarget.value || resetPassword.value.length < 6) return
  try {
    const resp = await authFetch(`/api/admin/users/${encodeURIComponent(resetTarget.value)}/reset-password`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_password: resetPassword.value }),
    })
    if (!resp.ok) { throw new Error((await resp.json().catch(()=>({detail:'重置失败'}))).detail) }
    ElMessage.success(`用户「${resetTarget.value}」密码已重置`)
    resetTarget.value = ''; resetPassword.value = ''
  } catch (e) { ElMessage.error(errorMessage(e, '重置失败')) }
}

async function handleBatchCreateUsers() {
  const lines = batchUsernames.value.split('\n').map(s => s.trim()).filter(Boolean)
  if (!lines.length) {
    ElMessage.warning('请输入用户名，每行一个')
    return
  }
  if (batchPassword.value.length < 6) {
    ElMessage.warning('密码至少6位')
    return
  }
  batchCreating.value = true
  try {
    const resp = await authFetch('/api/admin/users/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ usernames: lines, password: batchPassword.value }),
    })
    if (!resp.ok) { throw new Error('批量创建失败') }
    const result = await resp.json()
    const created = result.created?.length || 0
    const skipped = result.skipped?.length || 0
    const errors = result.errors?.length || 0
    let msg = `成功创建 ${created} 个用户`
    if (skipped) msg += `，${skipped} 个已存在跳过`
    if (errors) msg += `，${errors} 个出错`
    ElMessage.success(msg)
    batchUsernames.value = ''
    loadUsers()
  } catch (e) { ElMessage.error(errorMessage(e, '批量创建失败')) }
  finally { batchCreating.value = false }
}

function statusLabel(s) {
  return { pending: '排队中', running: '运行中', completed: '已完成', failed: '失败', cancelled: '已取消' }[s] || s
}
function statusClass(s) {
  return { completed: 'st-green', failed: 'st-red', running: 'st-amber', cancelled: 'st-muted' }[s] || 'st-muted'
}
function formatTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  return `${d.getMonth()+1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2,'0')}`
}

onMounted(loadUsers)

defineExpose({ loadUsers, users })
</script>

<template>
  <section class="admin-section">
    <h2>用户管理 <span class="user-count">{{ users.length }}</span></h2>
    <div class="user-grid">
      <div class="user-list">
        <div v-for="u in users" :key="u.username" class="user-card"
          :class="{ active: selectedUser?.username === u.username }" @click="selectUser(u)">
          <div class="user-avatar">{{ u.username[0] }}</div>
          <div class="user-meta">
            <span class="user-name">{{ u.username }}</span>
            <span class="user-role">{{ u.role === 'admin' ? '管理员' : '用户' }}</span>
          </div>
          <button v-if="u.role !== 'admin'" class="user-del" @click.stop="handleDeleteUser(u.username)" title="删除用户">✕</button>
        </div>
      </div>

      <div class="user-side">
        <!-- 创建用户 -->
        <div class="create-user-panel">
          <h3 class="create-title">创建新用户</h3>
          <div class="create-form">
            <input v-model="newUsername" type="text" placeholder="用户名（2-20字符）" class="create-input" @keydown.enter="handleCreateUser" />
            <input v-model="newPassword" type="password" placeholder="密码（至少6位）" class="create-input" @keydown.enter="handleCreateUser" />
            <button class="create-btn" :disabled="!newUsername.trim() || newPassword.length < 6 || creatingUser" @click="handleCreateUser">
              {{ creatingUser ? '创建中…' : '创建用户' }}
            </button>
          </div>
        </div>

        <!-- 批量创建用户 -->
        <div class="create-user-panel batch-panel">
          <h3 class="create-title">批量创建用户</h3>
          <div class="create-form">
            <textarea v-model="batchUsernames" placeholder="每行一个用户名，例如：&#10;user01&#10;user02&#10;user03" class="batch-textarea" rows="4"></textarea>
            <div class="batch-password-row">
              <span class="batch-label">默认密码</span>
              <input v-model="batchPassword" type="text" placeholder="至少 6 位" class="batch-password-input" />
            </div>
            <button class="create-btn" :disabled="!batchUsernames.trim() || batchPassword.length < 6 || batchCreating" @click="handleBatchCreateUsers">
              {{ batchCreating ? '创建中…' : '批量创建' }}
            </button>
          </div>
        </div>

        <!-- 重置密码 -->
        <div class="create-user-panel">
          <h3 class="create-title">重置密码</h3>
          <div class="create-form">
            <select v-model="resetTarget" class="create-input">
              <option value="" disabled>选择用户</option>
              <option v-for="u in users.filter(u => u.role !== 'admin')" :key="u.username" :value="u.username">{{ u.username }}</option>
            </select>
            <input v-model="resetPassword" type="password" placeholder="新密码（至少6位）" class="create-input" @keydown.enter="handleResetPassword" />
            <button class="create-btn" :disabled="!resetTarget || resetPassword.length < 6" @click="handleResetPassword">重置密码</button>
          </div>
        </div>
      </div>

      <div class="user-jobs-panel">
        <div v-if="!selectedUser" class="jobs-empty">← 点击用户查看任务列表</div>
        <div v-else>
          <div class="jobs-header">
            <span class="jobs-title">{{ selectedUser.username }} 的任务</span>
            <span class="jobs-count">{{ userJobs.length }} 个</span>
          </div>
          <div v-if="loadingJobs" class="jobs-loading">加载中…</div>
          <div v-else-if="!userJobs.length" class="jobs-empty">暂无任务</div>
          <div v-else class="jobs-list">
            <div v-for="job in userJobs" :key="job.job_id" class="job-row">
              <span class="job-dot" :class="statusClass(job.status)"></span>
              <span class="job-name">{{ job.name }}</span>
              <span class="job-status" :class="statusClass(job.status)">{{ statusLabel(job.status) }}</span>
              <span class="job-time">{{ formatTime(job.updated_at) }}</span>
            </div>
          </div>
        </div>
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
.user-count {
  font-size: 11px;
  font-weight: 700;
  color: var(--primary);
  background: var(--primary-soft);
  padding: 1px 8px;
  border-radius: var(--chip-radius);
  margin-left: 6px;
  vertical-align: middle;
}
.user-grid { display: grid; grid-template-columns: 200px 1fr; gap: 12px; }
.user-list { display: grid; gap: 4px; align-content: start; }
.user-card { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border: 1px solid var(--qc-border-subtle); border-radius: 8px; cursor: pointer; transition: all 0.15s; position: relative; }
.user-card:hover { border-color: var(--qc-border); background: var(--qc-raised); }
.user-card.active { border-color: var(--qc-amber); background: var(--qc-amber-dim); }
.user-avatar { width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; border-radius: 50%; background: var(--qc-raised); color: var(--qc-amber); font-size: 13px; font-weight: 700; flex-shrink: 0; }
.user-card.active .user-avatar { background: var(--qc-amber); color: var(--on-primary); }
.user-meta { display: flex; flex-direction: column; gap: 1px; flex: 1; min-width: 0; }
.user-name { font-size: 13px; font-weight: 600; color: var(--qc-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.user-role { font-size: 10px; color: var(--qc-text-muted); }
.user-card:hover .user-del { opacity: 1; }
.user-side { display: grid; gap: 8px; align-content: start; }
.create-user-panel { border: 1px dashed var(--qc-border); border-radius: 8px; padding: 10px; }
.create-title { margin: 0 0 6px; font-size: 11px; font-weight: 700; color: var(--qc-text-muted); text-transform: uppercase; letter-spacing: 0.3px; }
.create-form { display: grid; gap: 5px; }
.create-input { padding: 6px 10px; border: 1px solid var(--qc-border-subtle); border-radius: 6px; background: var(--qc-raised); color: var(--qc-text); font-size: 12px; outline: none; transition: border-color 0.15s; }
.create-input:focus { border-color: var(--qc-amber); }
.create-input::placeholder { color: var(--qc-text-muted); }
.create-btn:hover:not(:disabled) { opacity: 0.9; transform: translateY(-1px); background: var(--qc-primary-hover, #3b7fc7); }
.batch-panel { border-style: solid; border-color: var(--qc-amber); background: var(--qc-amber-dim); }
.batch-textarea {
  padding: 8px 10px;
  border: 1px solid var(--qc-border-subtle);
  border-radius: 6px;
  background: var(--qc-raised);
  color: var(--qc-text);
  font-size: 12px;
  outline: none;
  resize: vertical;
  min-height: 60px;
  font-family: inherit;
  transition: border-color 0.15s;
}
.batch-textarea:focus { border-color: var(--qc-amber); }
.batch-textarea::placeholder { color: var(--qc-text-muted); }
.batch-password-row { display: flex; align-items: center; gap: 8px; }
.batch-label { font-size: 11px; font-weight: 600; color: var(--qc-text-muted); white-space: nowrap; }
.batch-password-input {
  flex: 1;
  padding: 6px 10px;
  border: 1px solid var(--qc-border-subtle);
  border-radius: 6px;
  background: var(--qc-raised);
  color: var(--qc-text);
  font-size: 12px;
  outline: none;
  transition: border-color 0.15s;
}
.batch-password-input:focus { border-color: var(--qc-amber); }
.user-jobs-panel { grid-column: 1 / -1; border: 1px solid var(--qc-border-subtle); border-radius: 8px; background: var(--qc-raised); min-height: 120px; padding: 12px; }
.jobs-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.jobs-title { font-size: 14px; font-weight: 700; color: var(--qc-text); }
.jobs-count { font-size: 11px; color: var(--qc-text-muted); }
.jobs-empty { color: var(--qc-text-muted); font-size: 13px; padding: 30px 0; text-align: center; }
.jobs-loading { color: var(--qc-text-muted); font-size: 13px; padding: 20px 0; text-align: center; }
.jobs-list { display: grid; gap: 2px; max-height: 300px; overflow-y: auto; }
.job-row { display: flex; align-items: center; gap: 8px; padding: 7px 10px; border-radius: 6px; transition: background 0.1s; }
.job-row:hover { background: var(--qc-surface); }
.job-dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
.job-name { flex: 1; font-size: 12px; font-weight: 600; color: var(--qc-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.job-status { font-size: 11px; font-weight: 600; }
.job-time { font-size: 11px; color: var(--qc-text-muted); font-family: "SF Mono", "Consolas", monospace; }
.st-green { color: var(--qc-green); }
.st-red { color: var(--qc-red); }
.st-amber { color: var(--qc-amber); }
.st-muted { color: var(--qc-text-muted); }
@media (max-width: 700px) {
  .user-grid { grid-template-columns: 1fr; }
  .user-side { grid-template-columns: 1fr 1fr; }
}
</style>
