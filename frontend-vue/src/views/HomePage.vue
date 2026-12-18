<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { getStoredUser, logout, authFetch } from '../api'

const router = useRouter()
const currentUser = computed(() => getStoredUser())

// 功能开关（从 localStorage 读取，后台保存时同步）
const features = ref({
  video_detect: true,
  subtitle_detect: true,
  ai_subtitle: true,
  subtitle_chars: true,
  video_to_srt: true,
  script_split: true,
  vocal_separation: true,
  voice_clone: true,
})

function applyFeatures(values) {
  for (const key of Object.keys(features.value)) {
    if (typeof values?.[key] === 'boolean') features.value[key] = values[key]
  }
}

function loadFeatures() {
  try {
    const saved = localStorage.getItem('qc_features')
    if (saved) {
      applyFeatures(JSON.parse(saved))
      localStorage.setItem('qc_features', JSON.stringify(features.value))
    }
  } catch {}
  // 同时从服务器同步
  authFetch('/api/features').then(r => r.ok ? r.json() : null).then(data => {
    if (data) {
      applyFeatures(data)
      localStorage.setItem('qc_features', JSON.stringify(features.value))
    }
  }).catch(() => {})
}

async function handleLogout() {
  await logout()
  router.push('/login')
}

onMounted(loadFeatures)
</script>

<template>
  <div class="home-shell">
    <header class="home-header">
      <div class="header-inner">
        <div class="brand">
          <span class="brand-icon">QC</span>
          <div>
            <h1>短剧创作小助手</h1>
            <p class="eyebrow">Quality Control Console</p>
          </div>
        </div>
        <div class="header-actions">
          <div v-if="currentUser" class="user-pill">
            <span class="user-avatar">{{ currentUser.username[0] }}</span>
            <span class="user-name">{{ currentUser.username }}</span>
            <button class="logout-btn" @click="handleLogout">退出</button>
          </div>
          <el-tooltip content="后台管理" placement="bottom">
            <el-button class="hdr-btn" circle @click="router.push('/admin')">
              <el-icon :size="16"><Setting /></el-icon>
            </el-button>
          </el-tooltip>
        </div>
      </div>
    </header>

    <main class="home-main">
      <div class="home-content">
        <div class="home-hero">
          <p class="home-subtitle">选择检测类型</p>
          <p class="home-desc">从下方入口进入对应工具，任务与结果会实时同步到任务面板。</p>
        </div>
        <div class="entry-grid">
          <button v-if="features.video_detect" class="entry-card" @click="router.push('/video')">
            <div class="entry-icon video-icon">▶</div>
            <div class="entry-body">
              <h2>视频检测</h2>
              <p>规格校验 · 黑帧检测 · 闪帧检测</p>
            </div>
            <span class="entry-arrow">→</span>
          </button>
          <button v-if="features.subtitle_detect" class="entry-card" @click="router.push('/subtitle')">
            <div class="entry-icon subtitle-icon">Aa</div>
            <div class="entry-body">
              <h2>字幕校对</h2>
              <p>错字校对 · 专名检查 · 断句优化</p>
            </div>
            <span class="entry-arrow">→</span>
          </button>
          <button v-if="features.subtitle_chars" class="entry-card" @click="router.push('/check-subtitle')">
            <div class="entry-icon check-icon">📏</div>
            <div class="entry-body">
              <h2>字幕字数检测</h2>
              <p>字数校验 · 热词提取 · 热词校对</p>
            </div>
            <span class="entry-arrow">→</span>
          </button>
          <button v-if="features.video_to_srt" class="entry-card" @click="router.push('/video-to-srt')">
            <div class="entry-icon asr-icon">🎙</div>
            <div class="entry-body">
              <h2>视频转字幕</h2>
              <p>语音识别 · 自动生成 SRT · AI 校对</p>
            </div>
            <span class="entry-arrow">→</span>
          </button>
          <button v-if="features.script_split" class="entry-card" @click="router.push('/script-split')">
            <div class="entry-icon split-icon">✂</div>
            <div class="entry-body">
              <h2>剧本拆分和管理</h2>
              <p>按集数拆分 · 保存入库 · 全功能选择</p>
            </div>
            <span class="entry-arrow">→</span>
          </button>
          <button v-if="features.vocal_separation" class="entry-card" @click="router.push('/vocal-separation')">
            <div class="entry-icon vocal-icon">🎤</div>
            <div class="entry-body">
              <h2>人声分离</h2>
              <p>提取人声 · 提取伴奏 · 完整音轨分离</p>
            </div>
            <span class="entry-arrow">→</span>
          </button>
          <button v-if="features.voice_clone" class="entry-card" @click="router.push('/voice-clone')">
            <div class="entry-icon vocal-icon">🎙</div>
            <div class="entry-body">
              <h2>音色克隆</h2>
              <p>上传参考音频 · 自动转写 · 本地生成克隆语音</p>
            </div>
            <span class="entry-arrow">→</span>
          </button>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.home-shell {
  min-height: 100vh;
  background: var(--bg);
  display: flex;
  flex-direction: column;
}

.home-header {
  border-bottom: 1px solid var(--border);
  background: var(--card-bg);
  box-shadow: var(--shadow-sm);
  position: sticky;
  top: 0;
  z-index: 20;
}

.header-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  max-width: var(--layout-max);
  margin: 0 auto;
  padding: 12px 24px;
  gap: 16px;
}

.brand { display: flex; align-items: center; gap: 12px; }

.brand-icon {
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  background: linear-gradient(135deg, var(--primary), var(--primary-hover));
  color: var(--on-primary);
  font-size: 14px;
  font-weight: 800;
  font-family: var(--font-mono);
  letter-spacing: 0.5px;
  box-shadow: var(--shadow-hover);
}

h1 {
  margin: 0;
  font-size: var(--text-page);
  font-weight: var(--weight-page);
  letter-spacing: -0.3px;
  color: var(--text);
  line-height: 1.25;
}

.eyebrow {
  margin: 2px 0 0;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 1.4px;
  text-transform: uppercase;
  color: var(--text-muted);
}

.header-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; justify-content: flex-end; }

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

.user-pill {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 12px 4px 4px;
  border: 1px solid var(--border);
  border-radius: var(--chip-radius);
  background: var(--bg-subtle);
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
.user-name { font-size: 12px; font-weight: 600; color: var(--text-secondary); }

.home-main {
  flex: 1;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 40px 24px 56px;
}

.home-content {
  text-align: center;
  max-width: var(--layout-max);
  width: 100%;
}

.home-subtitle {
  margin: 0 0 8px;
  font-size: var(--text-page);
  font-weight: var(--weight-page);
  letter-spacing: -0.3px;
  color: var(--text);
}

.home-hero { margin-bottom: 28px; text-align: left; }

.home-desc {
  margin: 0;
  font-size: var(--text-body);
  color: var(--text-muted);
}

.entry-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--section-gap);
  text-align: left;
}

.entry-icon {
  width: 48px;
  height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  font-size: 20px;
  font-weight: 800;
  background: var(--primary-soft);
  color: var(--primary);
  transition: background-color var(--ease), color var(--ease);
}

.video-icon { background: var(--primary-soft); color: var(--primary); }
.subtitle-icon {
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-family: var(--font-mono);
  font-size: 16px;
  border: 1px solid var(--border-subtle);
}
.split-icon {
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 20px;
  border: 1px solid var(--border-subtle);
}
.asr-icon { background: var(--primary-soft); color: var(--primary); font-size: 20px; }
.check-icon {
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 20px;
  border: 1px solid var(--border-subtle);
}
.vocal-icon { background: var(--primary-soft); color: var(--primary); font-size: 20px; }

.entry-body { flex: 1; min-width: 0; width: 100%; }
.entry-body h2 {
  margin: 0 0 6px;
  font-size: var(--text-section);
  font-weight: var(--weight-section);
  letter-spacing: -0.2px;
  color: var(--text);
}
.entry-body p {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--text-muted);
  line-height: 1.55;
}

.entry-arrow {
  position: absolute;
  right: 20px;
  top: 28px;
  font-size: 18px;
  color: var(--text-muted);
  opacity: 0;
  transform: translateX(-4px);
  transition: opacity var(--ease), transform var(--ease), color var(--ease);
}
.entry-card:hover .entry-arrow {
  opacity: 1;
  color: var(--primary);
  transform: translateX(0);
}

@media (max-width: 960px) {
  .entry-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

@media (max-width: 700px) {
  .header-inner { padding: 12px 16px; }
  .home-main { padding: 24px 16px 40px; }
  .entry-grid { grid-template-columns: 1fr; gap: 12px; }
  .entry-body h2 { font-size: 15px; }
  .entry-arrow { top: 50%; margin-top: -10px; }
}
</style>
