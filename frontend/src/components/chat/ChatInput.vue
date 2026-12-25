<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import { fileContentUrl } from '../../api/files'
import type { ChatMode, SearchMode } from '../../types/chat'
import {
  isImageAttachment,
  parseStatusLabel,
  type UploadedFile,
} from '../../types/file'
import {
  IMAGE_MODE_LABEL,
  WRITING_MODE_LABEL,
  isImageMode,
  isWritingMode,
  modePlaceholder,
} from '../../utils/chat-mode'
import FileUploader from './FileUploader.vue'

const props = defineProps<{
  /** 没有选中会话或正在流式输出时为 true */
  disabled: boolean
  streaming: boolean
  conversationId: number | null
  mode: ChatMode
  /** 后端是否配置了联网搜索；false 时开关置灰。 */
  webSearchAvailable?: boolean
  /** 后端是否启用了视觉理解；false 时普通模式不能传图。 */
  visionAvailable?: boolean
  /** 后端是否启用了图片生成；false 时隐藏「图片生成」入口。 */
  imageGenerationAvailable?: boolean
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
const isImage = computed(() => isImageMode(props.mode))
const placeholder = computed(() => {
  if (props.disabled) {
    return isImage.value ? '正在生成图片…' : '正在生成回答…'
  }
  return modePlaceholder(props.mode)
})
// 图片模式只收图片；普通/写作模式在视觉不可用时只收文档。
const uploaderKind = computed<'documents' | 'images' | 'all'>(() => {
  if (isImage.value) return 'images'
  return props.visionAvailable === false ? 'documents' : 'all'
})
const imageAttachments = computed(() => attachments.value.filter(isImageAttachment))
const canSubmit = computed(() => {
  if (props.disabled) return false
  if (isImage.value) {
    // 生图必须有提示词；参考图只是补充。
    return text.value.trim().length > 0
  }
  return (
    text.value.trim().length > 0 ||
    (imageAttachments.value.length > 0 && props.visionAvailable !== false)
  )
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
  // 普通聊天允许「只发图片」；图片生成模式必须有提示词。
  if (!canSubmit.value) return
  if (!content && !imageAttachments.value.length) return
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
  // 生图模式只接受参考图；切进去时丢掉已选的文档。
  if (value === 'image') {
    attachments.value = attachments.value.filter(isImageAttachment)
  }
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
          :class="[
            `status-${file.parse_status}`,
            { 'attachment-image': isImageAttachment(file) },
          ]"
          :title="file.error_message ?? file.original_name"
        >
          <img
            v-if="isImageAttachment(file)"
            class="attachment-thumb"
            :src="fileContentUrl(file.file_id)"
            :alt="file.original_name"
          />
          <span class="attachment-name">{{ file.original_name }}</span>
          <span v-if="!isImageAttachment(file)" class="attachment-status">
            {{ parseStatusLabel(file.parse_status) }}
          </span>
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
          :kind="uploaderKind"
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
          <span>{{ WRITING_MODE_LABEL }}</span>
        </button>
        <button
          v-if="!isImage && imageGenerationAvailable"
          class="write-mode-entry image-mode-entry"
          type="button"
          title="进入图片生成模式"
          :disabled="disabled || streaming"
          @click="setMode('image')"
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
            <rect x="3" y="5" width="18" height="14" rx="2" />
            <circle cx="8.5" cy="10" r="1.5" />
            <path d="M21 15l-5-5L5 21" />
          </svg>
          <span>{{ IMAGE_MODE_LABEL }}</span>
        </button>
        <span v-if="isWriting" class="write-mode-chip">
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
          <span>{{ WRITING_MODE_LABEL }}</span>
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
        <span v-if="isImage" class="write-mode-chip image-mode-chip">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <rect x="3" y="5" width="18" height="14" rx="2" />
            <circle cx="8.5" cy="10" r="1.5" />
            <path d="M21 15l-5-5L5 21" />
          </svg>
          <span>{{ IMAGE_MODE_LABEL }}</span>
          <button
            class="write-mode-exit"
            type="button"
            aria-label="退出图片生成模式"
            title="退出图片生成模式"
            :disabled="disabled || streaming"
            @click="setMode('chat')"
          >
            ×
          </button>
        </span>
        <label
          v-if="!isImage"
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
        :disabled="!canSubmit"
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
