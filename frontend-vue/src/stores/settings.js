import { defineStore } from 'pinia'
import { ref } from 'vue'
import * as api from '../api'

export const useSettingsStore = defineStore('settings', () => {
  const deepseek = ref({
    configured: false,
    api_key_masked: '',
    base_url: '',
    model: '',
  })
  const rewriteRules = ref([])

  async function loadDeepSeek() {
    deepseek.value = await api.fetchDeepSeekSettings()
  }

  async function saveDeepSeek(payload) {
    deepseek.value = await api.saveDeepSeekSettings(payload)
  }

  async function testConnection() {
    return await api.testDeepSeekConnection()
  }

  async function loadRewriteRules() {
    rewriteRules.value = await api.fetchRewriteRules()
  }

  async function saveRules(rules) {
    rewriteRules.value = await api.saveRewriteRules(rules)
  }

  return {
    deepseek,
    rewriteRules,
    loadDeepSeek,
    saveDeepSeek,
    testConnection,
    loadRewriteRules,
    saveRules,
  }
})
