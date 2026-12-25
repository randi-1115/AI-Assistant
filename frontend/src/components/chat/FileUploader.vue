<script setup lang="ts">
import { computed, ref } from 'vue'

import { uploadFile } from '../../api/files'
import { ApiError } from '../../api/http'
import {
  IMAGE_EXTENSIONS,
  MAX_IMAGE_MB,
  MAX_UPLOAD_MB,
  SUPPORTED_UPLOAD_EXTENSIONS,
  type UploadedFile,
} from '../../types/file'

type UploaderKind = 'documents' | 'images' | 'all'

const props = withDefaults(
  defineProps<{
    disabled: boolean
    conversationId: number | null
    kind?: UploaderKind
  }>(),
  { kind: 'all' },
)

const emit = defineEmits<{ uploaded: [file: UploadedFile]; error: [message: string] }>()

const DOCUMENTS = new Set<string>(SUPPORTED_UPLOAD_EXTENSIONS)
const IMAGES = new Set<string>(IMAGE_EXTENSIONS)
const input = ref<HTMLInputElement | null>(null)
const uploading = ref(false)

const allowDocuments = computed(() => props.kind !== 'images')
const allowImages = computed(() => props.kind !== 'documents')
const acceptedExtensions = computed(() => [
  ...(allowDocuments.value ? SUPPORTED_UPLOAD_EXTENSIONS : []),
  ...(allowImages.value ? IMAGE_EXTENSIONS : []),
])
const buttonTitle = computed(() => {
  if (props.kind === 'images') return `上传参考图（最大 ${MAX_IMAGE_MB}MB）`
  if (props.kind === 'documents') return `上传文件（最大 ${MAX_UPLOAD_MB}MB）`
  return `上传文件或图片（文档 ${MAX_UPLOAD_MB}MB / 图片 ${MAX_IMAGE_MB}MB）`
})

function pick(): void {
  if (props.disabled || uploading.value) return
  input.value?.click()
}

function extensionOf(name: string): string {
  const index = name.lastIndexOf('.')
  return index >= 0 ? name.slice(index).toLowerCase() : ''
}

function describeError(caught: unknown): string {
  if (caught instanceof ApiError) return caught.message
  if (caught instanceof Error) return caught.message
  return '上传失败'
}

async function handleFiles(event: Event): Promise<void> {
  const target = event.target as HTMLInputElement
  const files = Array.from(target.files ?? [])
  // 立刻清空，保证同一文件可以再次选择。
  target.value = ''
  if (!files.length || props.disabled) return

  uploading.value = true
  try {
    for (const file of files) {
      const extension = extensionOf(file.name)
      const isImage = IMAGES.has(extension)
      if (isImage) {
        if (!allowImages.value) {
          emit('error', `当前模式不支持图片：${extension}`)
          continue
        }
        if (file.size > MAX_IMAGE_MB * 1024 * 1024) {
          emit('error', `${file.name} 超过 ${MAX_IMAGE_MB}MB`)
          continue
        }
      } else {
        if (!allowDocuments.value) {
          emit('error', `图片生成模式只接受图片，请上传参考图`)
          continue
        }
        if (!DOCUMENTS.has(extension)) {
          emit('error', `不支持的文件类型：${extension || '未知'}`)
          continue
        }
        if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
          emit('error', `${file.name} 超过 ${MAX_UPLOAD_MB}MB`)
          continue
        }
      }
      try {
        const uploaded = await uploadFile(file, props.conversationId)
        emit('uploaded', uploaded)
        // 图片的 ready 表示可用于视觉/参考图，不参与文本问答，不要误报。
        if (uploaded.kind !== 'image' && !uploaded.supported_for_qa) {
          emit(
            'error',
            uploaded.error_message ?? `${uploaded.original_name} 暂时不能用于问答`,
          )
        }
      } catch (caught) {
        emit('error', describeError(caught))
      }
    }
  } finally {
    uploading.value = false
  }
}
</script>

<template>
  <div class="file-uploader">
    <input
      ref="input"
      type="file"
      hidden
      multiple
      :accept="acceptedExtensions.join(',')"
      @change="handleFiles"
    />
    <button
      type="button"
      class="attach-button icon-button"
      :class="{ 'is-uploading': uploading }"
      :disabled="disabled || uploading"
      :title="uploading ? '上传中…' : buttonTitle"
      aria-label="上传文件"
      @click="pick"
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
  </div>
</template>
