import { onScopeDispose } from 'vue'
import { isAuthenticationError, onSessionCleared } from '../api/client.js'

const DEFAULT_TERMINAL_STATUSES = new Set(['completed', 'failed', 'cancelled'])

/**
 * Run non-overlapping asynchronous polling loops and dispose them with the
 * component scope.  A recursive timeout is used instead of setInterval so a
 * slow request can never overlap with the next request.
 */
export function usePolling() {
  const stopHandles = new Set()

  function start(request, {
    intervalMs = 1000,
    isTerminal = value => DEFAULT_TERMINAL_STATUSES.has(value?.status),
    onResult,
    onError,
  } = {}) {
    let stopped = false
    let timer = null

    const stop = () => {
      if (stopped) return
      stopped = true
      if (timer) window.clearTimeout(timer)
      stopHandles.delete(stop)
    }

    const tick = async () => {
      if (stopped) return
      try {
        const value = await request()
        if (stopped) return
        const terminal = isTerminal(value)
        try {
          await onResult?.(value)
        } catch (error) {
          // A completed task must not be polled again merely because UI-side
          // result handling (for example, downloading an output) failed.
          if (terminal || isAuthenticationError(error)) return stop()
          const shouldContinue = await onError?.(error)
          if (shouldContinue !== true) return stop()
        }
        if (terminal) return stop()
      } catch (error) {
        if (stopped) return
        if (isAuthenticationError(error)) return stop()
        const shouldContinue = await onError?.(error)
        if (shouldContinue !== true) return stop()
      }
      if (!stopped) timer = window.setTimeout(tick, intervalMs)
    }

    stopHandles.add(stop)
    tick()
    return stop
  }

  const stopAll = () => stopHandles.forEach(stop => stop())
  const unsubscribeSession = onSessionCleared(stopAll)
  onScopeDispose(() => { unsubscribeSession(); stopAll() })

  return { start, stopAll }
}
