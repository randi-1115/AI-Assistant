<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useConversationsStore } from '../../stores/conversations'

const store = useConversationsStore()
const router = useRouter()
const { items, currentId, loading, error } = storeToRefs(store)

const editingId = ref<number | null>(null)
const editingTitle = ref('')
const editInput = ref<HTMLInputElement | null>(null)

// 用函数式 ref 而不是 ref="name"：v-for 里的字符串 ref 会被收集成数组，
// 而这里同一时刻只渲染一个输入框，直接拿元素更直观。
function setEditInput(element: unknown): void {
  editInput.value = (element as HTMLInputElement | null) ?? null
}

async function startEdit(conversationId: number, title: string): Promise<void> {
  editingId.value = conversationId
  editingTitle.value = title
  await nextTick()
  editInput.value?.focus()
  editInput.value?.select()
}

async function commitEdit(): Promise<void> {
  const conversationId = editingId.value
  if (conversationId === null) return
  const title = editingTitle.value
  // 先退出编辑态，避免请求期间重复提交。
  editingId.value = null
  await store.rename(conversationId, title)
}

function cancelEdit(): void {
  editingId.value = null
}

async function confirmDelete(conversationId: number, title: string): Promise<void> {
  const ok = window.confirm(`确定删除会话「${title}」？该会话的消息会一并删除。`)
  if (!ok) return
  await store.remove(conversationId)
}

async function startNewChat(): Promise<void> {
  const created = await store.create()
  if (created) await router.push({ name: 'chat' })
}

function openConversation(conversationId: number): void {
  store.select(conversationId)
  // 从设置页点会话时回到聊天页；已经在聊天页时 push 同一路由是空操作。
  void router.push({ name: 'chat' })
}
</script>

<template>
  <div class="sidebar-inner">
    <button class="new-chat" type="button" @click="startNewChat">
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
      <span>新建对话</span>
    </button>

    <p v-if="error" class="sidebar-error">{{ error }}</p>

    <ul class="conversation-list">
      <li
        v-for="conversation in items"
        :key="conversation.id"
        class="conversation-item"
        :class="{ active: conversation.id === currentId }"
      >
        <input
          v-if="editingId === conversation.id"
          :ref="setEditInput"
          v-model="editingTitle"
          class="conversation-edit"
          type="text"
          maxlength="200"
          @keyup.enter="commitEdit"
          @keyup.esc="cancelEdit"
          @blur="commitEdit"
        />
        <template v-else>
          <button
            class="conversation-title"
            type="button"
            :title="conversation.title"
            @click="openConversation(conversation.id)"
            @dblclick="startEdit(conversation.id, conversation.title)"
          >
            {{ conversation.title }}
          </button>
          <span class="conversation-actions">
            <button
              type="button"
              title="重命名"
              @click="startEdit(conversation.id, conversation.title)"
            >
              ✎
            </button>
            <button
              type="button"
              title="删除"
              @click="confirmDelete(conversation.id, conversation.title)"
            >
              ✕
            </button>
          </span>
        </template>
      </li>
    </ul>

    <p v-if="loading" class="muted">加载中…</p>
    <p v-else-if="!items.length" class="muted">还没有会话。点上面的「新建对话」开始。</p>

    <div class="sidebar-footer">
      <RouterLink class="sidebar-settings-link" to="/settings">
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
        <span>设置</span>
      </RouterLink>
    </div>
  </div>
</template>
