<script setup lang="ts">
import { fileContentUrl } from '../../api/files'
import type { MessageImage } from '../../types/file'

defineProps<{ images: MessageImage[] }>()
</script>

<template>
  <div class="image-gallery">
    <figure v-for="image in images" :key="image.file_id" class="image-card">
      <a
        :href="fileContentUrl(image.file_id)"
        target="_blank"
        rel="noopener noreferrer"
        :title="image.revised_prompt ?? '打开原图'"
      >
        <img
          :src="fileContentUrl(image.file_id)"
          :alt="image.revised_prompt ?? `生成图片 ${image.file_id}`"
          loading="lazy"
        />
      </a>
      <figcaption class="image-card-actions">
        <span v-if="image.revised_prompt" class="image-caption" :title="image.revised_prompt">
          {{ image.revised_prompt }}
        </span>
        <a
          class="ghost-button"
          :href="fileContentUrl(image.file_id)"
          download
          title="下载图片"
        >
          下载
        </a>
      </figcaption>
    </figure>
  </div>
</template>
