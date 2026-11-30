<script setup lang="ts">
/** 设置页：只保留长期记忆开关与“清空全部记忆”。 */
import { storeToRefs } from 'pinia'
import { computed, onMounted, ref } from 'vue'

import ConversationSidebar from '../components/chat/ConversationSidebar.vue'
import AppLayout from '../components/layout/AppLayout.vue'
import { useConversationsStore } from '../stores/conversations'
import { useMCPStore } from '../stores/mcp'
import { useSettingsStore } from '../stores/settings'
import type { MCPServerState } from '../types/mcp'

const conversations = useConversationsStore()
const settings = useSettingsStore()
const mcp = useMCPStore()

const { capabilities } = storeToRefs(conversations)
const { memoryEnabled, memoryTotal, memoryActive, loading, saving, clearing, error } =
  storeToRefs(settings)
const { status: mcpStatus, enabled: mcpEnabled, servers: mcpServers, error: mcpError } =
  storeToRefs(mcp)

const memoryAvailable = computed(() => capabilities.value?.memory !== false)
const clearedMessage = ref('')

const MCP_STATE_LABELS: Record<MCPServerState, string> = {
  disabled: '未启用',
  starting: '启动中',
  ready: '就绪',
  failed: '失败',
  stopped: '已停止',
}

function mcpStateLabel(state: MCPServerState): string {
  return MCP_STATE_LABELS[state] ?? state
}

onMounted(async () => {
  await Promise.all([
    conversations.load(),
    conversations.loadCapabilities(),
    settings.load(),
    mcp.load(),
  ])
})

function onToggle(event: Event): void {
  const checked = (event.target as HTMLInputElement).checked
  void settings.setMemoryEnabled(checked)
}

async function clearAll(): Promise<void> {
  if (!window.confirm('确定清空全部记忆？此操作不可恢复。')) return
  clearedMessage.value = ''
  const deleted = await settings.clearMemories()
  if (deleted !== null) {
    clearedMessage.value = `已清空 ${deleted} 条记忆。`
  }
}
</script>

<template>
  <AppLayout>
    <template #sidebar>
      <ConversationSidebar />
    </template>

    <div class="settings-scroll">
      <header class="settings-header">
        <h1>设置</h1>
        <p class="muted">
          长期记忆默认开启。助手会从对话中提炼稳定偏好、目标和事实，用于后续回答；
          你可以随时关闭或清空。
        </p>
      </header>

      <section class="settings-section">
        <div class="setting-row">
          <div>
            <p class="setting-label">长期记忆</p>
            <p class="setting-hint">
              开启后每 2 条新消息最多提炼 3 条；关闭后停止提炼和注入。
            </p>
          </div>
          <label
            class="settings-switch"
            :class="{ disabled: !memoryAvailable || loading || saving }"
          >
            <input
              type="checkbox"
              :checked="memoryEnabled"
              :disabled="!memoryAvailable || loading || saving"
              @change="onToggle"
            />
            <span class="settings-switch-track" aria-hidden="true"></span>
            <span>{{ memoryEnabled ? '已开启' : '已关闭' }}</span>
          </label>
        </div>

        <p class="setting-count">
          已保存 {{ memoryTotal }} 条记忆 · 启用中 {{ memoryActive }} 条
        </p>
        <p v-if="!memoryAvailable" class="setting-hint">
          当前后端未启用记忆功能。
        </p>
        <p v-if="error" class="chat-error">{{ error }}</p>

        <div class="settings-actions">
          <button
            class="danger-button"
            type="button"
            :disabled="clearing || loading || memoryTotal === 0"
            @click="clearAll"
          >
            {{ clearing ? '清空中…' : '清空全部记忆' }}
          </button>
        </div>
        <p v-if="clearedMessage" class="setting-hint">{{ clearedMessage }}</p>
      </section>

      <section v-if="capabilities?.mcp" class="settings-section">
        <div class="setting-row">
          <div>
            <p class="setting-label">MCP 服务</p>
            <p class="setting-hint">
              由后端 <code>mcp_servers.json</code> 配置；这里只读展示状态，不提供编辑。
            </p>
          </div>
          <span
            class="mcp-state"
            :class="mcpEnabled ? 'state-ready' : 'state-disabled'"
          >
            {{ mcpEnabled ? '已启用' : '未启用' }}
          </span>
        </div>

        <p v-if="mcpError" class="chat-error">{{ mcpError }}</p>
        <p v-else-if="mcpStatus?.config_error" class="chat-error">
          {{ mcpStatus.config_error }}
        </p>
        <p v-else-if="!mcpStatus?.enabled" class="setting-hint">
          在 backend/.env 设置 MCP_ENABLED=true，并配置 backend/mcp_servers.json
          后重启后端。
        </p>
        <p v-else-if="!mcpServers.length" class="setting-hint">
          已启用，但还没有配置 MCP server。
        </p>
        <ul v-else class="mcp-server-list">
          <li
            v-for="server in mcpServers"
            :key="server.name"
            class="mcp-server-item"
          >
            <div class="mcp-server-head">
              <span class="mcp-server-name">{{ server.name }}</span>
              <span class="mcp-state" :class="`state-${server.state}`">
                {{ mcpStateLabel(server.state) }}
              </span>
            </div>
            <p class="setting-hint">{{ server.description || '无描述' }}</p>
            <p class="setting-hint">
              工具 {{ server.tool_count }} · 资源 {{ server.resource_count }} ·
              Prompt {{ server.prompt_count }}
            </p>
            <p v-if="server.tools.length" class="setting-hint">
              工具：{{ server.tools.join('、') }}
            </p>
            <p v-if="server.error" class="mcp-server-error">{{ server.error }}</p>
          </li>
        </ul>
      </section>

      <section class="settings-section">
        <p class="setting-label">说明</p>
        <ul class="setting-hint settings-list">
          <li>记忆只保存稳定偏好、目标和事实，不保存整段对话。</li>
          <li>提炼失败只记日志，不会影响正常聊天。</li>
          <li>关闭后停止提炼和注入；清空后旧记忆不再召回。</li>
        </ul>
      </section>
    </div>
  </AppLayout>
</template>
