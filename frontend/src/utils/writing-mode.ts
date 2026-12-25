/** 兼容层：模式工具已迁移到 chat-mode.ts。
 *
 * 保留这些别名，避免旧引用/旧测试一次性大改；新代码请直接 import chat-mode。
 */

import type { ChatMode } from '../types/chat'
import { DEFAULT_MODE, WRITING_MODE, parseChatMode, chatModeStorageKey } from './chat-mode'

export {
  DEFAULT_MODE,
  DEFAULT_PLACEHOLDER,
  WRITING_MODE,
  WRITING_MODE_LABEL,
  WRITING_PLACEHOLDER,
  isWritingMode,
} from './chat-mode'

export function parseWritingMode(raw: unknown): ChatMode {
  return parseChatMode(raw)
}

export function writingModeStorageKey(conversationId: number | null): string {
  return chatModeStorageKey(conversationId)
}

export function writingModeFromMetadata(
  metadata: Record<string, unknown> | null | undefined,
): ChatMode {
  return parseChatMode(metadata?.mode) === WRITING_MODE ? WRITING_MODE : DEFAULT_MODE
}
