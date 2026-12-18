import { defineStore } from 'pinia'
import { ref, computed, onScopeDispose } from 'vue'
import { ElMessageBox } from 'element-plus'
import * as api from '../api'
import { onSessionCleared } from '../api/client'

export const useJobsStore = defineStore('jobs', () => {
  const jobs = ref([])
  const selectedJobId = ref(null)
  const pollingIds = new Set()
  const abortControllers = new Map() // jobId → AbortController
  const unsubscribeSession = onSessionCleared(() => {
    for (const controller of abortControllers.values()) controller.abort()
    jobs.value = []
    selectedJobId.value = null
  })
  onScopeDispose(unsubscribeSession)

  const sortedJobs = computed(() => {
    return [...jobs.value].sort((a, b) => {
      const aIssue = hasIssues(a) ? 1 : 0
      const bIssue = hasIssues(b) ? 1 : 0
      if (aIssue !== bIssue) return bIssue - aIssue
      return (b.updated_at || 0) - (a.updated_at || 0)
    })
  })

  function sortedJobsByType(type) {
    return computed(() => {
      return sortedJobs.value.filter(j => (j.type || 'video') === type)
    })
  }

  const selectedJob = computed(() =>
    jobs.value.find(j => j.job_id === selectedJobId.value) || null
  )

  const runningCount = computed(() =>
    jobs.value.filter(j => j.status === 'running' || j.status === 'pending').length
  )

  function upsertJob(job) {
    const idx = jobs.value.findIndex(j => j.job_id === job.job_id)
    if (idx >= 0) {
      jobs.value[idx] = { ...jobs.value[idx], ...job }
    } else {
      jobs.value.push(job)
    }
  }

  function selectJob(jobId) {
    selectedJobId.value = jobId
  }

  async function loadJobs() {
    if (!api.isLoggedIn()) return
    try {
      const list = await api.fetchJobs()
      if (!api.isLoggedIn()) return
      list.forEach(upsertJob)
      if (!selectedJobId.value && list.length) {
        selectedJobId.value = list[0].job_id
      }
      list.filter(isRunning).forEach(j => pollJob(j.job_id))
    } catch (e) {
      if (api.isAuthenticationError(e)) return
      console.error('Failed to load jobs:', e)
    }
  }

  async function submitByUpload(formData, type = 'video') {
    const data = await api.createJobByUpload(formData)
    upsertJob({
      job_id: data.job_id,
      name: data.name,
      type,
      status: 'pending',
      progress: 0,
      eta_seconds: null,
      steps: [],
      result: null,
      error: null,
    })
    selectedJobId.value = data.job_id
    pollJob(data.job_id)
    return data
  }

  async function cancelJobById(jobId) {
    await api.cancelJob(jobId)
    const job = jobs.value.find(j => j.job_id === jobId)
    if (job) job.status = 'cancelled'
    // 停止轮询
    const ac = abortControllers.get(jobId)
    if (ac) { ac.abort(); abortControllers.delete(jobId) }
    pollingIds.delete(jobId)
  }

  async function retryJob(jobId) {
    const data = await api.retryJob(jobId)
    // 后端 retry 接口不返回 type，沿用原任务的类型，
    // 否则重试的字幕/ASR 任务会被硬编码归类到视频检测列表
    const old = jobs.value.find(j => j.job_id === jobId)
    upsertJob({
      job_id: data.job_id,
      name: data.name,
      type: old?.type || 'video',
      status: 'pending',
      progress: 0,
      eta_seconds: null,
      steps: [],
      result: null,
      error: null,
    })
    selectedJobId.value = data.job_id
    pollJob(data.job_id)
    return data
  }

  async function deleteJobById(jobId) {
    await api.deleteJob(jobId)
    // 停止轮询
    const ac = abortControllers.get(jobId)
    if (ac) { ac.abort(); abortControllers.delete(jobId) }
    pollingIds.delete(jobId)
    const idx = jobs.value.findIndex(j => j.job_id === jobId)
    if (idx >= 0) jobs.value.splice(idx, 1)
    if (selectedJobId.value === jobId) {
      selectedJobId.value = jobs.value[0]?.job_id || null
    }
  }

  async function clearFinished() {
    await api.clearFinishedJobs()
    // 清理所有已完成任务的轮询
    jobs.value.filter(j => !isRunning(j)).forEach(j => {
      const ac = abortControllers.get(j.job_id)
      if (ac) { ac.abort(); abortControllers.delete(j.job_id) }
      pollingIds.delete(j.job_id)
    })
    jobs.value = jobs.value.filter(j => isRunning(j))
    if (selectedJobId.value && !jobs.value.find(j => j.job_id === selectedJobId.value)) {
      selectedJobId.value = jobs.value[0]?.job_id || null
    }
  }

  async function clearFinishedByType(type) {
    const toClear = jobs.value.filter(j =>
      (j.type || 'video') === type && !isRunning(j)
    )
    for (const job of toClear) {
      try { await api.deleteJob(job.job_id) } catch {}
    }
    // 清理轮询
    toClear.forEach(j => {
      const ac = abortControllers.get(j.job_id)
      if (ac) { ac.abort(); abortControllers.delete(j.job_id) }
      pollingIds.delete(j.job_id)
    })
    jobs.value = jobs.value.filter(j =>
      !((j.type || 'video') === type && !isRunning(j))
    )
    if (selectedJobId.value && !jobs.value.find(j => j.job_id === selectedJobId.value)) {
      selectedJobId.value = jobs.value[0]?.job_id || null
    }
  }

  async function confirmJob(jobId, confirmed) {
    await api.confirmJob(jobId, confirmed)
    const job = jobs.value.find(j => j.job_id === jobId)
    if (job) {
      job.needs_confirmation = false
      job.confirmation_type = null
      job.confirmation_data = null
    }
  }

  // Dual of composables/usePolling.js: that composable owns component-scoped
  // non-overlapping ticks and takes an `onError` callback whose return value
  // decides whether polling continues (`onError: () => true` keeps going).
  // This store keeps its own delay+retry loop because each job needs its own
  // AbortController plus store-level upserts; its error handling mirrors the
  // same contract: a transient error keeps the loop alive (like
  // `onError: () => true`) until MAX_RETRIES, after which we stop (like
  // returning non-true from onError) and mark the job failed.
  async function pollJob(jobId) {
    if (!api.isLoggedIn() || pollingIds.has(jobId)) return
    pollingIds.add(jobId)

    const ac = new AbortController()
    abortControllers.set(jobId, ac)

    let interval = 1000
    let retries = 0
    const MAX_RETRIES = 10
    let confirmationShown = false

    try {
      while (!ac.signal.aborted && api.isLoggedIn()) {
        try {
          // 携带 abort signal：取消任务时能中止在途请求，
          // 避免取消前的旧快照回写覆盖本地状态
          const data = await api.fetchJob(jobId, { signal: ac.signal })
          if (ac.signal.aborted) break
          upsertJob(data)
          retries = 0 // 成功重置重试计数
          interval = 1000 // 成功重置间隔

          if (data.status === 'completed' || data.status === 'failed' || data.status === 'cancelled') break

          // 检测是否需要用户确认
          if (data.needs_confirmation && !confirmationShown) {
            confirmationShown = true
            const confirmType = data.confirmation_type
            const confirmData = data.confirmation_data || {}

            // 弹出确认对话框
            try {
              await ElMessageBox.confirm(
                confirmData.message || 'AI服务连接失败，是否重试？',
                '需要确认',
                {
                  confirmButtonText: '重试',
                  cancelButtonText: '取消',
                  type: 'warning',
                  distinguishCancelAndClose: true,
                }
              )
              // 用户确认重试
              await api.confirmJob(jobId, true)
              confirmationShown = false
            } catch (action) {
              if (action === 'close' || action === 'cancel') {
                // 用户取消
                await api.confirmJob(jobId, false)
              }
            }
          }

          // 渐进退避：30s 后 2s，120s 后 5s
          const elapsed = (Date.now() - (data.created_at * 1000)) / 1000
          if (elapsed > 120) interval = 5000
          else if (elapsed > 30) interval = 2000

          await delay(interval, ac.signal)
        } catch (e) {
          if (ac.signal.aborted) break
          // An expired login stops polling; it does not change the server job's status.
          if (api.isAuthenticationError(e) || e.response?.status === 403) break
          // 404：任务已被删除，停止轮询
          if (e.response?.status === 404) {
            const idx = jobs.value.findIndex(j => j.job_id === jobId)
            if (idx >= 0) jobs.value.splice(idx, 1)
            break
          }
          // 与 usePolling 的 onError: () => true 对齐：错误默认继续轮询，
          // 仅在超过 MAX_RETRIES 后停止（等价于 onError 返回非 true）。
          retries++
          if (retries >= MAX_RETRIES) {
            const job = jobs.value.find(j => j.job_id === jobId)
            if (job) { job.status = 'failed'; job.error = api.errorMessage(e, `网络错误（重试 ${MAX_RETRIES} 次）`) }
            break
          }
          await delay(2000 * retries, ac.signal) // 递增等待
        }
      }
    } finally {
      pollingIds.delete(jobId)
      abortControllers.delete(jobId)
      const job = jobs.value.find(item => item.job_id === jobId)
      if (
        ac.signal.aborted
        && typeof document !== 'undefined'
        && !document.hidden
        && api.isLoggedIn()
        && isRunning(job)
      ) {
        queueMicrotask(() => pollJob(jobId))
      }
    }
  }

  // 标签页不可见时暂停轮询，可见时恢复
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) {
        // 页面隐藏时取消在途轮询
        for (const ac of abortControllers.values()) ac.abort()
      } else if (api.isLoggedIn()) {
        // Reconcile the latest server status after returning to this tab.
        void loadJobs()
      }
    })
  }

  return {
    jobs,
    sortedJobs,
    sortedJobsByType,
    selectedJobId,
    selectedJob,
    runningCount,
    selectJob,
    loadJobs,
    submitByUpload,
    cancelJobById,
    retryJob,
    deleteJobById,
    clearFinished,
    clearFinishedByType,
    upsertJob,
    pollJob,
    confirmJob,
  }
})

function isRunning(job) {
  return job.status === 'running' || job.status === 'pending'
}

function hasIssues(job) {
  if (job.status !== 'completed' || !job.result) return false
  const s = job.result.summary || {}
  return (s.video_spec_issues || 0) > 0
    || (s.subtitle_length_violations || 0) > 0 || (s.subtitle_qc_corrections || 0) > 0
}

function delay(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { resolve(); return }
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => { clearTimeout(timer); resolve() }, { once: true })
  })
}
