<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { onMounted, ref, watch } from 'vue'

import ChatInput from '../components/chat/ChatInput.vue'
import ConversationSidebar from '../components/chat/ConversationSidebar.vue'
import MessageList from '../components/chat/MessageList.vue'
import AppLayout from '../components/layout/AppLayout.vue'
import { useChatStore } from '../stores/chat'
import { useConversationsStore } from '../stores/conversations'
import type { ChatMode, SearchMode } from '../types/chat'
import type { UploadedFile } from '../types/file'
import {
  DEFAULT_MODE,
  IMAGE_MODE,
  chatModeStorageKey,
  parseChatMode,
} from '../utils/chat-mode'

const conversations = useConversationsStore()
const chat = useChatStore()

const { currentId, capabilities } = storeToRefs(conversations)
const { messages, loading, streaming, error } = storeToRefs(chat)

const mode = ref<ChatMode>(readStoredMode(null))

function readStoredMode(conversationId: number | null): ChatMode {
  try {
    return parseChatMode(localStorage.getItem(chatModeStorageKey(conversationId)))
  } catch {
    // 隐私模式/禁用存储时回退普通对话。
    return DEFAULT_MODE
  }
}

function writeStoredMode(conversationId: number | null, value: ChatMode): void {
  try {
    localStorage.setItem(chatModeStorageKey(conversationId), value)
  } catch {
    // 存储失败不影响当前会话内使用。
  }
}

/** 后端没启用图片生成时，不保留可能从旧版本存下来的 image 模式。 */
function normalizeMode(value: ChatMode): ChatMode {
  if (value === IMAGE_MODE && !capabilities.value?.image_generation) {
    return DEFAULT_MODE
  }
  return value
}

onMounted(async () => {
  await Promise.all([conversations.load(), conversations.loadCapabilities()])
  mode.value = normalizeMode(readStoredMode(currentId.value))
  if (currentId.value !== null) {
    await chat.loadMessages(currentId.value)
  }
})

// 切换会话时加载对应历史与写作模式。所有加载都经过 chat store 的加载令牌，
// 因此这个 watcher 和「用户立刻开始发消息」不会互相覆盖。
watch(currentId, async (conversationId) => {
  mode.value = normalizeMode(readStoredMode(conversationId))
  if (conversationId === null) {
    chat.clear()
    return
  }
  await chat.loadMessages(conversationId)
})

function handleModeChange(value: ChatMode): void {
  mode.value = value
  writeStoredMode(currentId.value, value)
}

async function handleSend(
  content: string,
  attachments: UploadedFile[],
  searchMode: SearchMode,
  modeValue: ChatMode,
): Promise<void> {
  let conversationId = currentId.value
  let createdNew = false
  // 还没有会话时直接开聊：自动建一个再发。
  if (conversationId === null) {
    const created = await conversations.create()
    if (!created) return
    conversationId = created.id
    createdNew = true
  }
  if (createdNew) {
    // 先落到新会话的 key，再让 currentId watcher 读取，避免模式被重置。
    writeStoredMode(conversationId, modeValue)
    // 下一个新会话默认普通对话。
    writeStoredMode(null, DEFAULT_MODE)
    mode.value = modeValue
  }
  await chat.sendMessage(conversationId, content, attachments, searchMode, modeValue)
}

async function handleRegenerate(): Promise<void> {
  if (currentId.value === null) return
  await chat.regenerate(currentId.value)
}
</script>

<template>
  <AppLayout>
    <template #sidebar>
      <ConversationSidebar />
    </template>

    <MessageList
      :messages="messages"
      :loading="loading"
      :streaming="streaming"
      :error="error"
      @regenerate="handleRegenerate"
      @dismiss-error="chat.clearError()"
    />

    <ChatInput
      :disabled="streaming"
      :streaming="streaming"
      :conversation-id="currentId"
      :mode="mode"
      :web-search-available="capabilities?.web_search ?? true"
      :vision-available="capabilities?.vision ?? false"
      :image-generation-available="capabilities?.image_generation ?? false"
      @send="handleSend"
      @mode-change="handleModeChange"
      @stop="chat.stop()"
    />
  </AppLayout>
</template>
