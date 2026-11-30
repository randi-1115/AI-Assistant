/** MCP 服务只读状态。 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { getMCPStatus } from '../api/mcp'
import type { MCPStatus } from '../types/mcp'
import { describeError } from './conversations'

export const useMCPStore = defineStore('mcp', () => {
  const status = ref<MCPStatus | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  const enabled = computed(() => status.value?.enabled ?? false)
  const servers = computed(() => status.value?.servers ?? [])

  async function load(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      status.value = await getMCPStatus()
    } catch (caught) {
      error.value = describeError(caught)
    } finally {
      loading.value = false
    }
  }

  return { status, loading, error, enabled, servers, load }
})
