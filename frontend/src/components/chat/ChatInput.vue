<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import type { ChatMode, SearchMode } from '../../types/chat'
import { parseStatusLabel, type UploadedFile } from '../../types/file'
import {
  DEFAULT_PLACEHOLDER,
  WRITING_PLACEHOLDER,
  isWritingMode,
} from '../../utils/writing-mode'
import FileUploader from './FileUploader.vue'

const props = defineProps<{
  /** 没有选中会话或正在流式输出时为 true */
  disabled: boolean
  streaming: boolean
  conversationId: number | null
  mode: ChatMode
  /** 后端是否配置了联网搜索；false 时开关置灰。 */
  webSearchAvailable?: boolean
}>()

const emit = defineEmits<{
  send: [
    content: string,
    attachments: UploadedFile[],
    searchMode: SearchMode,
    mode: ChatMode,
  ]
  'mode-change': [mode: ChatMode]
  stop: []
}>()

const MAX_TEXTAREA_HEIGHT = 200

const text = ref('')
const textarea = ref<HTMLTextAreaElement | null>(null)
const attachments = ref<UploadedFile[]>([])
const uploadError = ref<string | null>(null)
const webSearch = ref(false)

const isWriting = computed(() => isWritingMode(props.mode))
const placeholder = computed(() => {
  if (props.disabled) return '正在生成回答…'
  return isWriting.value ? WRITING_PLACEHOLDER : DEFAULT_PLACEHOLDER
})

function addAttachment(file: UploadedFile): void {
  uploadError.value = null
  if (attachments.value.some((item) => item.file_id === file.file_id)) return
  attachments.value.push(file)
}

function handleUploadError(message: string): void {
  uploadError.value = message
}

function removeAttachment(fileId: number): void {
  attachments.value = attachments.value.filter((item) => item.file_id !== fileId)
}

function resizeTextarea(): void {
  const element = textarea.value
  if (!element) return
  element.style.height = 'auto'
  element.style.height = `${Math.min(element.scrollHeight, MAX_TEXTAREA_HEIGHT)}px`
}

function submit(): void {
  const content = text.value.trim()
  if (!content || props.disabled) return
  const pending = [...attachments.value]
  const searchMode: SearchMode =
    props.webSearchAvailable === false ? 'off' : webSearch.value ? 'auto' : 'off'
  text.value = ''
  attachments.value = []
  uploadError.value = null
  // 联网搜索开关和写作模式是用户偏好，发送后保留，不重置。
  emit('send', content, pending, searchMode, props.mode)
  void nextTick(resizeTextarea)
}

function setMode(value: ChatMode): void {
  emit('mode-change', value)
  void nextTick(() => textarea.value?.focus())
}

function handleKeydown(event: KeyboardEvent): void {
  // isComposing：中文输入法选词时的回车是「确认候选」，不能当作发送。
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
  event.preventDefault()
  submit()
}

function focus(): void {
  textarea.value?.focus()
}

defineExpose({ focus })
</script>

<template>
  <form class="composer" @submit.prevent="submit">
    <div class="composer-body">
      <div v-if="attachments.length" class="attachment-chips">
        <span
          v-for="file in attachments"
          :key="file.file_id"
          class="attachment-chip"
          :class="`status-${file.parse_status}`"
          :title="file.error_message ?? file.original_name"
        >
          <span class="attachment-name">{{ file.original_name }}</span>
          <span class="attachment-status">{{ parseStatusLabel(file.parse_status) }}</span>
          <button
            type="button"
            class="chip-remove"
            aria-label="移除附件"
            :disabled="disabled || streaming"
            @click="removeAttachment(file.file_id)"
          >
            ×
          </button>
        </span>
      </div>

      <textarea
        ref="textarea"
        v-model="text"
        aria-label="输入消息"
        :placeholder="placeholder"
        :disabled="disabled"
        rows="1"
        maxlength="10000"
        @input="resizeTextarea"
        @keydown="handleKeydown"
      />

      <p v-if="uploadError" class="upload-error">{{ uploadError }}</p>
    </div>

    <div class="composer-actions">
      <div class="composer-actions-left">
        <FileUploader
          :disabled="disabled || streaming"
          :conversation-id="conversationId"
          @uploaded="addAttachment"
          @error="handleUploadError"
        />
        <button
          v-if="!isWriting"
          class="write-mode-entry"
          type="button"
          title="进入帮我写作模式"
          :disabled="disabled || streaming"
          @click="setMode('write')"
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
            <path d="M12 20h9" />
            <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
          </svg>
          <span>帮我写作</span>
        </button>
        <span v-else class="write-mode-chip">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M12 20h9" />
            <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
          </svg>
          <span>帮我写作</span>
          <button
            class="write-mode-exit"
            type="button"
            aria-label="退出写作模式"
            title="退出写作模式"
            :disabled="disabled || streaming"
            @click="setMode('chat')"
          >
            ×
          </button>
        </span>
        <label
          class="search-toggle"
          :class="{ active: webSearch }"
          :title="
            webSearchAvailable === false
              ? '后端未配置联网搜索（Tavily / SerpApi）'
              : '联网搜索：允许模型在需要时搜索网页（会把问题发送给搜索服务）'
          "
        >
          <input
            v-model="webSearch"
            type="checkbox"
            :disabled="disabled || streaming || webSearchAvailable === false"
          />
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="9" />
            <path d="M3 12h18" />
            <path d="M12 3a15 15 0 0 1 0 18a15 15 0 0 1 0-18z" />
          </svg>
          <span>联网搜索</span>
        </label>
      </div>

      <button
        v-if="streaming"
        class="send-button stop-button"
        type="button"
        title="停止生成"
        aria-label="停止生成"
        @click="emit('stop')"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <rect x="8" y="8" width="8" height="8" rx="1.5" fill="currentColor" />
        </svg>
      </button>
      <button
        v-else
        class="send-button"
        type="submit"
        title="发送"
        aria-label="发送"
        :disabled="disabled || !text.trim()"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M12 19V5" />
          <path d="M6 11l6-6 6 6" />
        </svg>
      </button>
    </div>
  </form>
</template>
