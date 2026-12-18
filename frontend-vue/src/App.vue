<script setup>
import { useSettingsStore } from './stores/settings'
import { onBeforeUnmount, onMounted } from 'vue'
import { isLoggedIn, startSessionHeartbeat, stopSessionHeartbeat } from './api'

const settingsStore = useSettingsStore()

onMounted(() => {
  if (isLoggedIn()) {
    startSessionHeartbeat()
    settingsStore.loadDeepSeek()
    settingsStore.loadRewriteRules()
  }
})

onBeforeUnmount(() => stopSessionHeartbeat())
</script>

<template>
  <router-view />
</template>
