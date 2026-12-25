<script setup lang="ts">
import { computed, ref } from 'vue'

import { fileContentUrl } from '../../api/files'
import { isImageAttachment, parseStatusLabel } from '../../types/file'
import type { Message, MessageStatus } from '../../types/message'
import { chatModeFromMetadata, modeLabel } from '../../utils/chat-mode'
import { renderMarkdown } from '../../utils/markdown'
import {
  attachmentsFromMetadata,
  imageStatusFromMetadata,
  imagesFromMetadata,
  sourcesFromMetadata,
  toolStatusesFromMetadata,
} from '../../utils/source'
import ImageGallery from './ImageGallery.vue'
import SourceList from './SourceList.vue'
import ToolStatus from './ToolStatus.vue'

const props = defineProps<{ message: Message }>()

const copied = ref(false)
let copiedTimer: number | undefined

const isUser = computed(() => props.message.role === 'user')
const attachments = computed(() => attachmentsFromMetadata(props.message.metadata_json))
const sources = computed(() => sourcesFromMetadata(props.message.metadata_json))
const toolStatuses = computed(() => toolStatusesFromMetadata(props.message.metadata_json))
const images = computed(() => imagesFromMetadata(props.message.metadata_json))
const imageStatus = computed(() => imageStatusFromMetadata(props.message.metadata_json))
const messageMode = computed(() => chatModeFromMetadata(props.message.metadata_json))
const modeBadge = computed(() => (isUser.value ? modeLabel(messageMode.value) : ''))

// 用户消息按纯文本显示（用户写什么就是什么），只有助手回答走 Markdown。
const renderedHtml = computed(() =>
  isUser.value ? '' : renderMarkdown(props.message.content),
)

const STATUS_LABELS: Record<MessageStatus, string> = {
  streaming: '正在生成…',
  complete: '',
  interrupted: '已停止生成',
  failed: '生成失败',
}

const statusLabel = computed(() => {
  if (imageStatus.value) {
    return imageStatus.value.message ?? '正在生成图片…'
  }
  return STATUS_LABELS[props.message.status] ?? ''
})

async function copyContent(): Promise<void> {
  try {
    await navigator.clipboard.writeText(props.message.content)
  } catch {
    // 非安全上下文（比如 http 下用 IP 访问）没有剪贴板权限，静默失败即可。
    return
  }
  copied.value = true
  window.clearTimeout(copiedTimer)
  copiedTimer = window.setTimeout(() => {
    copied.value = false
  }, 1500)
}

/** 代码块复制走事件委托：Markdown 渲染出的 HTML 里带 .code-copy 按钮。 */
async function handleContentClick(event: MouseEvent): Promise<void> {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('.code-copy')
  if (!button) return
  const code = button.closest('.code-block')?.querySelector('pre code')?.textContent
  if (!code) return
  try {
    await navigator.clipboard.writeText(code)
  } catch {
    return
  }
  const original = button.textContent
  button.textContent = '已复制'
  window.setTimeout(() => {
    button.textContent = original
  }, 1500)
}
</script>

<template>
  <article class="bubble" :class="[isUser ? 'bubble-user' : 'bubble-assistant', `status-${message.status}`]">
    <div class="bubble-role">{{ isUser ? '我' : 'AI 助手' }}</div>

    <div
      v-if="modeBadge"
      class="message-mode"
      :class="{ 'message-mode-image': messageMode === 'image' }"
    >
      {{ modeBadge }}
    </div>
    <div v-if="isUser && message.content" class="bubble-content bubble-plain">
      {{ message.content }}
    </div>
    <!-- eslint-disable-next-line vue/no-v-html -- 内容经过 markdown-it（html:false）渲染，不透传原始 HTML -->
    <div
      v-else
      class="bubble-content markdown-body"
      v-html="renderedHtml"
      @click="handleContentClick"
    />

    <div v-if="isUser && attachments.length" class="attachment-chips bubble-attachments">
      <template v-for="attachment in attachments" :key="attachment.id">
        <a
          v-if="isImageAttachment(attachment)"
          class="attachment-image"
          :href="fileContentUrl(attachment.id)"
          target="_blank"
          rel="noopener noreferrer"
          :title="attachment.name"
        >
          <img
            class="attachment-thumb"
            :src="fileContentUrl(attachment.id)"
            :alt="attachment.name"
            loading="lazy"
          />
        </a>
        <span
          v-else
          class="attachment-chip"
          :class="`status-${attachment.parse_status}`"
          :title="attachment.error_message ?? attachment.name"
        >
          <span class="attachment-name">{{ attachment.name }}</span>
          <span class="attachment-status">
            {{ parseStatusLabel(attachment.parse_status) }}
          </span>
        </span>
      </template>
    </div>

    <ImageGallery v-if="!isUser && images.length" :images="images" />

    <ToolStatus v-if="!isUser" :statuses="toolStatuses" />
    <SourceList v-if="!isUser" :sources="sources" />

    <div v-if="!isUser" class="bubble-footer">
      <span v-if="statusLabel" class="bubble-status">{{ statusLabel }}</span>
      <button
        v-if="message.content"
        class="ghost-button"
        type="button"
        :disabled="message.status === 'streaming'"
        @click="copyContent"
      >
        {{ copied ? '已复制' : '复制' }}
      </button>
    </div>
  </article>
</template>
