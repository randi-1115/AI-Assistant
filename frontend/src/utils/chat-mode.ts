/** 输入框模式：普通对话 chat ↔ 帮我写作 write ↔ 图片生成 image。 */

import type { ChatMode } from '../types/chat'

export const DEFAULT_MODE: ChatMode = 'chat'
export const WRITING_MODE: ChatMode = 'write'
export const IMAGE_MODE: ChatMode = 'image'

export const WRITING_MODE_LABEL = '帮我写作'
export const IMAGE_MODE_LABEL = '图片生成'

export const DEFAULT_PLACEHOLDER = '给 AI 发送消息…'
export const WRITING_PLACEHOLDER = '输入主题和写作要求'
export const IMAGE_PLACEHOLDER = '描述你想要的图片；上传参考图后可描述修改要求'

/** 当前启用的创作模式；其余枚举（polish 等）保留契约但不进入 UI。 */
export const CREATION_MODES: readonly ChatMode[] = [WRITING_MODE, IMAGE_MODE]

export function isWritingMode(mode: ChatMode): boolean {
  return mode === WRITING_MODE
}

export function isImageMode(mode: ChatMode): boolean {
  return mode === IMAGE_MODE
}

export function isCreationMode(mode: ChatMode): boolean {
  return CREATION_MODES.includes(mode)
}

/** 只接受 write / image；其他值（包括旧版 polish/translate）回退普通对话。 */
export function parseChatMode(raw: unknown): ChatMode {
  if (raw === WRITING_MODE) return WRITING_MODE
  if (raw === IMAGE_MODE) return IMAGE_MODE
  return DEFAULT_MODE
}

export function chatModeStorageKey(conversationId: number | null): string {
  return `ai-assistant.chat-mode.${conversationId ?? 'new'}`
}

export function chatModeFromMetadata(
  metadata: Record<string, unknown> | null | undefined,
): ChatMode {
  return parseChatMode(metadata?.mode)
}

export function modeLabel(mode: ChatMode): string {
  if (mode === WRITING_MODE) return WRITING_MODE_LABEL
  if (mode === IMAGE_MODE) return IMAGE_MODE_LABEL
  return ''
}

export function modePlaceholder(mode: ChatMode): string {
  if (mode === WRITING_MODE) return WRITING_PLACEHOLDER
  if (mode === IMAGE_MODE) return IMAGE_PLACEHOLDER
  return DEFAULT_PLACEHOLDER
}
