<script setup>
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useJobsStore } from '../stores/jobs'
import { useSettingsStore } from '../stores/settings'
import AppHeader from '../components/AppHeader.vue'
import SubtitlePanel from '../components/SubtitlePanel.vue'
import JobList from '../components/JobList.vue'
import JobDetail from '../components/JobDetail.vue'

const router = useRouter()
const jobsStore = useJobsStore()
const settingsStore = useSettingsStore()

onMounted(() => {
  jobsStore.loadJobs()
  settingsStore.loadDeepSeek()
  settingsStore.loadRewriteRules()
})
</script>

<template>
  <div class="page-shell">
    <AppHeader>
      <template #nav>
        <button class="back-btn" @click="router.push('/')">
          <span class="back-icon">←</span>
          <span>首页</span>
          <span class="crumb-sep">/</span>
          <span class="crumb-current">字幕校对</span>
        </button>
      </template>
    </AppHeader>
    <main class="page-main">
      <header class="page-heading">
        <h1 class="page-title">字幕校对</h1>
        <p class="page-desc">错字校对 · 专名检查 · 断句优化</p>
      </header>
      <div class="workspace">
        <aside class="left-rail"><SubtitlePanel /></aside>
        <div class="center-stage"><JobList type="subtitle" /></div>
        <div class="right-stage"><JobDetail /></div>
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
  max-width: var(--layout-wide);
  margin: 0 auto;
  padding: var(--section-gap) 24px 40px;
  box-sizing: border-box;
}
.page-heading { margin-bottom: var(--section-gap); }
.page-title {
  margin: 0;
  font-size: var(--text-page);
  font-weight: var(--weight-page);
  letter-spacing: -0.3px;
  color: var(--text);
}
.page-desc {
  margin: 6px 0 0;
  font-size: var(--text-body);
  color: var(--text-muted);
}
.workspace {
  display: grid;
  grid-template-columns: 340px 300px minmax(0, 1fr);
  gap: var(--section-gap);
  align-items: start;
}
.left-rail { display: grid; gap: var(--space-2); }



.crumb-sep { color: var(--text-muted); opacity: 0.7; }
.crumb-current { color: var(--text); }


@media (max-width: 1200px) {
  .workspace { grid-template-columns: 340px minmax(0, 1fr); }
  .center-stage { order: -1; }
  .right-stage { grid-column: 1 / -1; }
}
@media (max-width: 768px) {
  .page-main { padding: 16px 14px 28px; }
  .workspace { grid-template-columns: 1fr; }
}
</style>
