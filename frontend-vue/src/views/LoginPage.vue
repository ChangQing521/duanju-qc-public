<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { errorMessage, login } from '../api'
import { ElMessage } from 'element-plus'

const router = useRouter()
const username = ref('')
const password = ref('')
const loading = ref(false)

async function handleLogin() {
  if (!username.value.trim() || !password.value) return
  loading.value = true
  try {
    await login(username.value.trim(), password.value)
    ElMessage.success('登录成功')
    router.push('/')
  } catch (e) {
    ElMessage.error(errorMessage(e, '登录失败'))
  } finally {
    loading.value = false
  }
}

function onKeydown(e) {
  if (e.key === 'Enter') handleLogin()
}
</script>

<template>
  <div class="login-shell">
    <div class="login-card">
      <div class="login-brand">
        <span class="brand-icon">QC</span>
        <h1>短剧创作小助手</h1>
        <p class="brand-sub">Quality Control Console</p>
      </div>

      <div class="login-form">
        <label class="field">
          <span class="field-label">用户名</span>
          <input
            v-model="username"
            type="text"
            placeholder="输入用户名"
            class="field-input"
            autocomplete="username"
            @keydown="onKeydown"
          />
        </label>
        <label class="field">
          <span class="field-label">密码</span>
          <input
            v-model="password"
            type="password"
            placeholder="输入密码"
            class="field-input"
            autocomplete="current-password"
            @keydown="onKeydown"
          />
        </label>

        <button class="submit-btn" :disabled="!username.trim() || !password || loading" @click="handleLogin">
          {{ loading ? '请稍候…' : '登录' }}
        </button>

        <p class="hint-text">没有账号？请联系管理员创建</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login-shell {
  min-height: 100vh;
  background:
    radial-gradient(1200px 520px at 50% -10%, var(--primary-soft), transparent 60%),
    var(--bg);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.login-card {
  width: 100%;
  max-width: 400px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: 16px;
  overflow: hidden;
  box-shadow: var(--shadow-lg);
  transition: box-shadow var(--ease), transform var(--ease);
}

.login-card::before {
  content: "";
  display: block;
  height: 4px;
  background: linear-gradient(90deg, var(--primary), var(--primary-hover), color-mix(in srgb, var(--primary) 40%, var(--success)));
}

.login-brand {
  text-align: center;
  padding: 36px 28px 24px;
  border-bottom: 1px solid var(--border-subtle);
}

.brand-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 64px;
  height: 64px;
  border-radius: 16px;
  background: linear-gradient(135deg, var(--primary), var(--primary-hover));
  color: var(--on-primary);
  font-size: 20px;
  font-weight: 800;
  font-family: var(--font-mono);
  letter-spacing: 1px;
  margin-bottom: 18px;
  box-shadow: var(--shadow-hover);
}

.login-brand h1 {
  margin: 0;
  font-size: var(--text-page);
  font-weight: var(--weight-page);
  letter-spacing: -0.3px;
  color: var(--text);
}

.brand-sub {
  margin: 6px 0 0;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 1.6px;
  text-transform: uppercase;
  color: var(--text-muted);
}

.login-form {
  padding: 28px;
  display: grid;
  gap: 18px;
}

.field { display: grid; gap: 8px; }
.field-label {
  font-size: var(--text-caption);
  font-weight: var(--weight-strong);
  color: var(--text-secondary);
  letter-spacing: 0.2px;
}
.field-input {
  height: 44px;
  padding: 0 14px;
  border: 1px solid var(--border);
  border-radius: var(--control-radius);
  background: var(--bg-elevated);
  color: var(--text);
  font-size: var(--text-body);
  outline: none;
  transition: border-color var(--ease), box-shadow var(--ease);
  box-sizing: border-box;
}
.field-input:hover { border-color: var(--text-muted); }
.field-input:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--primary-soft);
}
.field-input::placeholder { color: var(--text-muted); }
.submit-btn:hover:not(:disabled) {
  background: var(--primary-hover);
  box-shadow: var(--shadow-hover);
  transform: translateY(-1px);
}
.submit-btn:active:not(:disabled) {
  background: var(--primary-active);
  transform: translateY(0);
}

.hint-text {
  text-align: center;
  font-size: var(--text-caption);
  color: var(--text-muted);
  margin: 0;
}
</style>
