<script setup>
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useJobsStore } from '../stores/jobs'
import { getStoredUser, logout, authFetch } from '../api'
import { ElMessage } from 'element-plus'

const router = useRouter()
const jobsStore = useJobsStore()
const currentUser = computed(() => getStoredUser())

const statusText = computed(() => {
  const n = jobsStore.runningCount
  return n ? `${n} 任务运行中` : '待机'
})

async function handleLogout() {
  await logout()
  router.push('/login')
}

// Feedback
const feedbackVisible = ref(false)
const feedbackName = ref('')
const feedbackContact = ref('')
const feedbackText = ref('')
const feedbackSubmitting = ref(false)

async function submitFeedback() {
  if (!feedbackText.value.trim()) return
  feedbackSubmitting.value = true
  try {
    const resp = await authFetch('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: feedbackName.value.trim(),
        contact: feedbackContact.value.trim(),
        message: feedbackText.value.trim(),
      }),
    })
    if (resp.ok) {
      ElMessage.success('感谢反馈！')
      feedbackName.value = ''
      feedbackContact.value = ''
      feedbackText.value = ''
      feedbackVisible.value = false
    }
  } catch { ElMessage.error('提交失败') }
  feedbackSubmitting.value = false
}
</script>

<template>
  <header class="app-header">
    <div class="header-inner">
      <div class="header-left">
        <slot name="nav" />
        <div class="brand-mark">
          <span class="brand-icon">QC</span>
        </div>
        <div class="brand-text">
          <h1>短剧创作小助手</h1>
          <p class="eyebrow">Quality Control Console</p>
        </div>
      </div>
      <div class="header-right">
        <div class="status-indicator" :class="{ active: jobsStore.runningCount }">
          <span class="status-dot"></span>
          <span class="status-label">{{ statusText }}</span>
        </div>
        <div v-if="currentUser" class="user-info">
          <span class="user-avatar">{{ currentUser.username[0] }}</span>
          <span class="user-name">{{ currentUser.username }}</span>
          <button class="logout-btn" @click="handleLogout">退出</button>
        </div>
        <el-tooltip content="反馈意见" placement="bottom">
          <el-button class="hdr-btn" circle @click="feedbackVisible = true">
            <el-icon :size="16"><ChatDotRound /></el-icon>
          </el-button>
        </el-tooltip>
      </div>
    </div>
  </header>

  <!-- Feedback dialog -->
  <el-dialog v-model="feedbackVisible" title="反馈意见" width="420px" :close-on-click-modal="false">
    <div class="feedback-form">
      <el-input v-model="feedbackName" placeholder="你的名字（选填）" />
      <el-input v-model="feedbackContact" placeholder="联系方式：微信/手机/邮箱（选填）" />
      <el-input
        v-model="feedbackText"
        type="textarea"
        :rows="5"
        placeholder="请描述你的问题或建议…"
        maxlength="500"
        show-word-limit
      />
    </div>
    <template #footer>
      <el-button @click="feedbackVisible = false">取消</el-button>
      <el-button type="primary" :disabled="!feedbackText.trim() || feedbackSubmitting" @click="submitFeedback">
        {{ feedbackSubmitting ? '提交中…' : '提交' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.app-header {
  border-bottom: 1px solid var(--border);
  background: var(--card-bg);
  box-shadow: var(--shadow-sm);
  position: sticky;
  top: 0;
  z-index: 30;
}

.header-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  max-width: var(--layout-wide);
  margin: 0 auto;
  padding: 10px 24px;
  gap: 16px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.brand-mark {
  position: relative;
  flex-shrink: 0;
}

.brand-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: linear-gradient(135deg, var(--primary), var(--primary-hover));
  color: var(--on-primary);
  font-size: 14px;
  font-weight: 800;
  letter-spacing: 1px;
  font-family: var(--font-mono);
  box-shadow: var(--shadow-hover);
}

.brand-text h1 {
  margin: 0;
  font-size: 16px;
  font-weight: var(--weight-page);
  letter-spacing: -0.3px;
  line-height: 1.25;
  color: var(--text);
  white-space: nowrap;
}

.eyebrow {
  margin: 2px 0 0;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 1.4px;
  text-transform: uppercase;
  color: var(--text-muted);
  white-space: nowrap;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.status-indicator {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px;
  border-radius: var(--chip-radius);
  background: var(--bg-subtle);
  border: 1px solid var(--border);
  transition: all var(--ease);
}

.status-indicator.active {
  border-color: color-mix(in srgb, var(--primary) 35%, var(--border));
  background: var(--primary-soft);
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-muted);
  transition: background-color var(--ease);
}

.status-indicator.active .status-dot {
  background: var(--primary);
  box-shadow: 0 0 0 3px var(--primary-soft);
  animation: dot-pulse 2s ease infinite;
}

@keyframes dot-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.45; }
}

.status-label {
  font-size: var(--text-caption);
  font-weight: var(--weight-strong);
  color: var(--text-secondary);
  letter-spacing: 0.2px;
  white-space: nowrap;
}

.status-indicator.active .status-label {
  color: var(--primary);
}

.hdr-btn {
  background: var(--bg-subtle) !important;
  border: 1px solid var(--border) !important;
  color: var(--text-secondary) !important;
  transition: all var(--ease) !important;
}
.hdr-btn:hover {
  border-color: var(--primary) !important;
  color: var(--primary) !important;
  background: var(--primary-soft) !important;
}

.feedback-form {
  display: grid;
  gap: 10px;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 12px 4px 4px;
  border: 1px solid var(--border);
  border-radius: var(--chip-radius);
  background: var(--bg-subtle);
  transition: border-color var(--ease);
}

.user-info:hover {
  border-color: color-mix(in srgb, var(--primary) 30%, var(--border));
}

.user-avatar {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--primary-soft);
  color: var(--primary);
  font-size: 12px;
  font-weight: 700;
}

.user-name {
  font-size: var(--text-caption);
  font-weight: var(--weight-strong);
  color: var(--text-secondary);
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 720px) {
  .header-inner { padding: 10px 14px; }
  .eyebrow { display: none; }
  .brand-text h1 { font-size: 14px; }
  .status-indicator { display: none; }
}
</style>
