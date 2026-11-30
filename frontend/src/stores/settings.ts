/** 设置页状态：记忆开关、条数、清空全部。 */

import { defineStore } from 'pinia'
import { ref } from 'vue'

import * as memoriesApi from '../api/memories'
import * as settingsApi from '../api/settings'
import type { AppSettings } from '../types/settings'
import { describeError } from './conversations'

export const useSettingsStore = defineStore('settings', () => {
  // 后端默认开启；初始值也用 true，避免首屏闪一下“关闭”。
  const memoryEnabled = ref(true)
  const memoryTotal = ref(0)
  const memoryActive = ref(0)
  const loading = ref(false)
  const saving = ref(false)
  const clearing = ref(false)
  const error = ref<string | null>(null)

  function apply(settings: AppSettings): void {
    memoryEnabled.value = settings.memory_enabled
    memoryTotal.value = settings.memory_total
    memoryActive.value = settings.memory_active
  }

  async function load(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      apply(await settingsApi.getSettings())
    } catch (caught) {
      error.value = describeError(caught)
    } finally {
      loading.value = false
    }
  }

  async function setMemoryEnabled(value: boolean): Promise<void> {
    const previous = memoryEnabled.value
    memoryEnabled.value = value
    saving.value = true
    error.value = null
    try {
      apply(await settingsApi.updateSettings({ memory_enabled: value }))
    } catch (caught) {
      memoryEnabled.value = previous
      error.value = describeError(caught)
    } finally {
      saving.value = false
    }
  }

  async function clearMemories(): Promise<number | null> {
    clearing.value = true
    error.value = null
    try {
      const result = await memoriesApi.clearMemories()
      memoryTotal.value = 0
      memoryActive.value = 0
      return result.deleted
    } catch (caught) {
      error.value = describeError(caught)
      return null
    } finally {
      clearing.value = false
    }
  }

  return {
    memoryEnabled,
    memoryTotal,
    memoryActive,
    loading,
    saving,
    clearing,
    error,
    load,
    setMemoryEnabled,
    clearMemories,
  }
})
