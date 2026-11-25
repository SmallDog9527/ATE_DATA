import { ref, computed, onUnmounted } from 'vue'

export function useTurnTimer() {
  const elapsedSeconds = ref(0)
  const isTiming = ref(false)
  const hasCompleted = ref(false)

  let startTimestamp = 0
  let intervalId: number | null = null

  function clearTimer() {
    if (intervalId !== null) {
      window.clearInterval(intervalId)
      intervalId = null
    }
  }

  function syncElapsed() {
    if (!startTimestamp) return
    elapsedSeconds.value = Math.max(0, Math.floor((Date.now() - startTimestamp) / 1000))
  }

  function start() {
    clearTimer()
    startTimestamp = Date.now()
    elapsedSeconds.value = 0
    isTiming.value = true
    hasCompleted.value = false
    intervalId = window.setInterval(syncElapsed, 250)
  }

  function stop() {
    if (isTiming.value) {
      syncElapsed()
      hasCompleted.value = true
    }
    clearTimer()
    isTiming.value = false
  }

  function reset() {
    clearTimer()
    startTimestamp = 0
    elapsedSeconds.value = 0
    isTiming.value = false
    hasCompleted.value = false
  }

  const formattedTime = computed(() => {
    const total = elapsedSeconds.value
    const hours = Math.floor(total / 3600)
    const minutes = Math.floor((total % 3600) / 60)
    const seconds = total % 60
    const ss = String(seconds).padStart(2, '0')
    if (hours > 0) {
      return `${hours}:${String(minutes).padStart(2, '0')}:${ss}`
    }
    return `${minutes}:${ss}`
  })

  onUnmounted(() => {
    clearTimer()
  })

  return {
    elapsedSeconds,
    isTiming,
    hasCompleted,
    formattedTime,
    start,
    stop,
    reset,
  }
}
