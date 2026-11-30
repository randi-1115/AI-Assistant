/** “帮我写作”单一模式：普通对话 chat ↔ 写作模式 write。 */

import type { ChatMode } from '../types/chat'

export const DEFAULT_MODE: ChatMode = 'chat'
export const WRITING_MODE: ChatMode = 'write'
export const WRITING_MODE_LABEL = '帮我写作'
export const WRITING_PLACEHOLDER = '输入主题和写作要求'
export const DEFAULT_PLACEHOLDER = '给 AI 发送消息…'

export function isWritingMode(mode: ChatMode): boolean {
  return mode === WRITING_MODE
}

/** 只接受 write；其他值（包括旧版 polish/translate）回退普通对话。 */
export function parseWritingMode(raw: unknown): ChatMode {
  return raw === WRITING_MODE ? WRITING_MODE : DEFAULT_MODE
}

export function writingModeStorageKey(conversationId: number | null): string {
  return `ai-assistant.chat-mode.${conversationId ?? 'new'}`
}

export function writingModeFromMetadata(
  metadata: Record<string, unknown> | null | undefined,
): ChatMode {
  return parseWritingMode(metadata?.mode)
}
