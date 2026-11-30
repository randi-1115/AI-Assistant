<script setup lang="ts">
/** 三栏骨架：左侧会话列表 + 右侧聊天区。
 *  侧栏支持折叠成图标栏，状态记在 localStorage，刷新后保持。 */
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { useConversationsStore } from '../../stores/conversations'

const STORAGE_KEY = 'ai-assistant.sidebar-collapsed'
const conversations = useConversationsStore()
const router = useRouter()

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === '1'
  } catch {
    // 隐私模式/禁用存储时不影响使用。
    return false
  }
}

const collapsed = ref(readCollapsed())

watch(collapsed, (value) => {
  try {
    localStorage.setItem(STORAGE_KEY, value ? '1' : '0')
  } catch {
    // 忽略存储失败。
  }
})

function toggleSidebar(): void {
  collapsed.value = !collapsed.value
}

async function createConversation(): Promise<void> {
  const created = await conversations.create()
  // 折叠状态下看不到错误提示，失败时自动展开，避免用户以为按钮没反应。
  if (!created) {
    collapsed.value = false
    return
  }
  // 从设置页点击折叠栏的新建按钮时回到聊天页。
  await router.push({ name: 'chat' })
}
</script>

<template>
  <main class="app-shell" :class="{ 'sidebar-collapsed': collapsed }">
    <aside class="sidebar">
      <div class="sidebar-header">
        <span v-if="!collapsed" class="sidebar-brand">AI 助手</span>
        <button
          class="icon-button sidebar-toggle"
          type="button"
          :title="collapsed ? '展开侧栏' : '收起侧栏'"
          :aria-label="collapsed ? '展开侧栏' : '收起侧栏'"
          @click="toggleSidebar"
        >
          <svg
            v-if="collapsed"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <rect x="3" y="4" width="18" height="16" rx="2" />
            <path d="M9 4v16" />
            <path d="M12.5 9l3 3-3 3" />
          </svg>
          <svg
            v-else
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <rect x="3" y="4" width="18" height="16" rx="2" />
            <path d="M9 4v16" />
            <path d="M15.5 9l-3 3 3 3" />
          </svg>
        </button>
      </div>

      <div v-if="!collapsed" class="sidebar-body">
        <slot name="sidebar" />
      </div>
      <div v-else class="sidebar-rail">
        <button
          class="icon-button rail-new"
          type="button"
          title="新建对话"
          aria-label="新建对话"
          @click="createConversation"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            aria-hidden="true"
          >
            <path d="M12 5v14M5 12h14" />
          </svg>
        </button>
        <RouterLink
          class="icon-button rail-settings"
          to="/settings"
          title="设置"
          aria-label="设置"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="3" />
            <path
              d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.11-1.55 1.7 1.7 0 0 0-1.88.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.88 1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1.11 1.7 1.7 0 0 0-.34-1.88l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.88.34H9a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.88-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.88V9a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1z"
            />
          </svg>
        </RouterLink>
      </div>
    </aside>

    <section class="chat-panel">
      <slot />
    </section>
  </main>
</template>
