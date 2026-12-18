<script setup>
import { computed } from 'vue'

const props = defineProps({
  title: String,
  items: Array,
  type: String,
})
const emit = defineEmits(['seek'])
const isEmpty = computed(() => !props.items?.length)
const count = computed(() => props.items?.length || 0)

function timecodeToMs(value) {
  const first = String(value).split('-->')[0].trim()
  const m = first.match(/(\d{2}):(\d{2}):(\d{2}),(\d{3})/)
  if (!m) return 0
  return Number(m[1]) * 3600000 + Number(m[2]) * 60000 + Number(m[3]) * 1000 + Number(m[4])
}
</script>

<template>
  <div class="result-section" :class="{ 'section-clean': isEmpty }">
    <div class="section-header" @click="$el.parentElement.classList.toggle('collapsed')">
      <span class="section-title">{{ title }}</span>
      <span class="section-count" :class="count > 0 ? 'count-fail' : 'count-pass'">{{ count }}</span>
      <span class="section-chevron">›</span>
    </div>

    <div class="section-body">
      <div v-if="isEmpty" class="section-empty">
        <span class="pass-mark">✓</span> 未发现问题
      </div>

      <!-- Spec issues -->
      <template v-else-if="type === 'spec'">
        <div v-for="(item, idx) in items" :key="idx" class="issue-row stagger-item">
          <span class="issue-severity">WARN</span>
          <span class="issue-text">{{ item }}</span>
        </div>
      </template>

      <!-- Black frames -->
      <template v-else-if="type === 'black'">
        <div class="result-table">
          <div class="tbl-header">
            <span class="col-tc">时间段</span>
            <span class="col-dur">持续</span>
            <span class="col-num">帧</span>
            <span class="col-num">置信度</span>
          </div>
          <div v-for="(row, idx) in items" :key="idx" class="tbl-row stagger-item" @click="emit('seek', row.start_ms)">
            <span class="col-tc"><code class="tc"><span class="tc-icon">▶</span>{{ row.display_range || row.start_timecode }}</code></span>
            <span class="col-dur"><span class="dur-badge">{{ row.duration_ms }}ms</span></span>
            <span class="col-num">{{ row.frame_count }}</span>
            <span class="col-num">{{ row.confidence }}</span>
          </div>
        </div>
      </template>

      <!-- Flash frames -->
      <template v-else-if="type === 'flash'">
        <div class="result-table">
          <div class="tbl-header">
            <span class="col-tc">时间点</span>
            <span class="col-num">帧</span>
            <span class="col-num">前差</span>
            <span class="col-num">后差</span>
            <span class="col-num">置信度</span>
          </div>
          <div v-for="(row, idx) in items" :key="idx" class="tbl-row stagger-item" @click="emit('seek', row.time_ms)">
            <span class="col-tc"><code class="tc"><span class="tc-icon">▶</span>{{ row.display_time || row.timecode }}</code></span>
            <span class="col-num">{{ row.frame_index }}</span>
            <span class="col-num">{{ row.prev_delta }}</span>
            <span class="col-num">{{ row.next_delta }}</span>
            <span class="col-num">{{ row.confidence }}</span>
          </div>
        </div>
      </template>

      <!-- Subtitle issues -->
      <template v-else-if="type === 'subtitle'">
        <div class="result-table">
          <div class="tbl-header">
            <span class="col-tc">时间</span>
            <span class="col-pos">位置</span>
            <span class="col-content">内容</span>
          </div>
          <div v-for="(row, idx) in items" :key="idx" class="tbl-row stagger-item" @click="emit('seek', timecodeToMs(row.timecode))">
            <span class="col-tc"><code class="tc"><span class="tc-icon">▶</span>{{ row.display_range || row.timecode }}</code></span>
            <span class="col-pos">{{ row.subtitle_index }}:{{ row.line_number }}</span>
            <span class="col-content">
              <span class="sub-text">{{ row.line }}</span>
              <span class="char-badge">{{ row.effective_chars }}字</span>
            </span>
          </div>
        </div>
      </template>

      <!-- AI issues -->
      <template v-else-if="type === 'ai'">
        <div v-for="(item, idx) in items" :key="idx" class="ai-card stagger-item">
          <div class="ai-head">
            <span class="ai-idx">SRT #{{ item.subtitle_index ?? '—' }}</span>
            <span class="ai-types">{{ (item.issue_types || []).join(' · ') || 'AI 校对' }}</span>
          </div>
          <div class="ai-body">
            <div class="ai-field">
              <span class="ai-label">原文</span>
              <span class="ai-val">{{ item.original_text || '—' }}</span>
            </div>
            <div class="ai-field">
              <span class="ai-label">修正</span>
              <span class="ai-val ai-corrected">
                <template v-if="item.corrected_segments?.length">
                  <span v-for="(seg, si) in item.corrected_segments" :key="si">{{ seg }}<br v-if="si < item.corrected_segments.length - 1" /></span>
                </template>
                <span v-else class="ai-muted">未修正</span>
              </span>
            </div>
            <div v-if="item.reason" class="ai-field">
              <span class="ai-label">依据</span>
              <span class="ai-val">{{ item.reason }}</span>
            </div>
            <div v-if="item.split_count > 1" class="ai-split">
              1 → {{ item.split_count }} 条拆分
            </div>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.result-section {
  border: 1px solid var(--qc-border-subtle);
  border-radius: 8px;
  overflow: hidden;
}

.section-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: var(--qc-raised);
  cursor: pointer;
  user-select: none;
  transition: background 0.15s;
}
.section-header:hover { background: var(--qc-border-subtle); }

.section-title {
  flex: 1;
  font-size: 13px;
  font-weight: 700;
  color: var(--qc-text);
  letter-spacing: -0.1px;
}

.section-count {
  font-size: 11px;
  font-weight: 800;
  font-family: "SF Mono", "Consolas", monospace;
  padding: 1px 7px;
  border-radius: 100px;
}
.count-pass { background: var(--qc-green-dim); color: var(--qc-green); }
.count-fail { background: var(--qc-red-dim); color: var(--qc-red); }

.section-chevron {
  color: var(--qc-text-muted);
  font-size: 14px;
  transition: transform 0.2s;
}
.result-section.collapsed .section-chevron { transform: rotate(0deg); }
.result-section:not(.collapsed) .section-chevron { transform: rotate(90deg); }
.result-section.collapsed .section-body { display: none; }

.section-body {
  padding: 4px;
}

.section-empty {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px;
  color: var(--qc-text-muted);
  font-size: 12px;
}
.pass-mark {
  color: var(--qc-green);
  font-weight: 700;
}

/* Issue row (spec) */
.issue-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 6px;
  margin-bottom: 2px;
}
.issue-row:hover { background: var(--qc-raised); }
.issue-severity {
  font-size: 9px;
  font-weight: 800;
  letter-spacing: 0.5px;
  color: var(--qc-amber);
  background: var(--qc-amber-dim);
  padding: 2px 6px;
  border-radius: 3px;
  font-family: "SF Mono", "Consolas", monospace;
  flex-shrink: 0;
}
.issue-text { font-size: 12px; color: var(--qc-text-dim); }

/* Table */
.result-table {
  font-size: 12px;
}
.tbl-header {
  display: flex;
  gap: 8px;
  padding: 6px 12px;
  color: var(--qc-text-muted);
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  border-bottom: 1px solid var(--qc-border-subtle);
}
.tbl-row {
  display: flex;
  gap: 8px;
  padding: 7px 12px;
  align-items: center;
  border-bottom: 1px solid var(--qc-border-subtle);
  cursor: pointer;
  transition: background 0.1s;
}
.tbl-row:last-child { border-bottom: none; }
.tbl-row:hover { background: var(--qc-raised); }

.col-tc { flex: 0 0 auto; }
.col-dur { flex: 0 0 80px; }
.col-num { flex: 0 0 60px; text-align: right; font-family: "SF Mono", "Consolas", monospace; color: var(--qc-text-dim); }
.col-pos { flex: 0 0 60px; font-family: "SF Mono", "Consolas", monospace; color: var(--qc-text-dim); }
.col-content { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; }

.tc {
  font-family: "SF Mono", "Cascadia Code", "Consolas", "Menlo", monospace;
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.3px;
  color: var(--qc-amber);
  background: var(--qc-amber-dim);
  padding: 2px 7px;
  border-radius: 4px;
  cursor: pointer;
  transition: all 0.15s;
  border: none;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.tc:hover {
  background: color-mix(in srgb, var(--primary) 22%, transparent);
  box-shadow: 0 0 8px var(--qc-amber-dim);
}
.tc-icon { font-size: 9px; opacity: 0.6; }

.dur-badge {
  font-family: "SF Mono", "Consolas", monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--qc-red);
  background: var(--qc-red-dim);
  padding: 1px 6px;
  border-radius: 3px;
}

.sub-text { color: var(--qc-text-dim); }
.char-badge {
  font-size: 10px;
  font-weight: 700;
  color: var(--qc-red);
  background: var(--qc-red-dim);
  padding: 1px 5px;
  border-radius: 3px;
  font-family: "SF Mono", "Consolas", monospace;
  flex-shrink: 0;
}

/* AI cards */
.ai-card {
  padding: 12px;
  margin: 4px;
  border-radius: 8px;
  background: var(--qc-raised);
  border: 1px solid var(--qc-border-subtle);
  transition: border-color 0.15s;
}
.ai-card:hover { border-color: var(--qc-border); }

.ai-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.ai-idx {
  font-size: 11px;
  font-weight: 700;
  font-family: "SF Mono", "Consolas", monospace;
  color: var(--qc-amber);
  background: var(--qc-amber-dim);
  padding: 2px 8px;
  border-radius: 4px;
}
.ai-types {
  font-size: 11px;
  color: var(--qc-text-muted);
  font-weight: 500;
}

.ai-body { display: grid; gap: 6px; }
.ai-field {
  display: grid;
  grid-template-columns: 36px 1fr;
  gap: 8px;
  font-size: 12px;
  line-height: 1.6;
}
.ai-label {
  color: var(--qc-text-muted);
  font-weight: 600;
  font-size: 10px;
  text-transform: uppercase;
  letter-spacing: 0.3px;
  padding-top: 1px;
}
.ai-val { color: var(--qc-text-dim); overflow-wrap: anywhere; }
.ai-corrected { color: var(--qc-text); font-weight: 500; }
.ai-muted { color: var(--qc-text-muted); font-style: italic; }
.ai-split {
  margin-top: 4px;
  font-size: 10px;
  font-weight: 700;
  color: var(--qc-amber);
  font-family: "SF Mono", "Consolas", monospace;
  letter-spacing: 0.3px;
}
</style>
