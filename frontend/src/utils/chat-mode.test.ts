import { describe, expect, it } from 'vitest'

import {
  DEFAULT_MODE,
  IMAGE_MODE,
  chatModeFromMetadata,
  chatModeStorageKey,
  isCreationMode,
  isImageMode,
  isWritingMode,
  modeLabel,
  modePlaceholder,
  parseChatMode,
} from './chat-mode'

describe('chat mode helpers', () => {
  it('accepts chat/write/image and falls back to chat', () => {
    expect(parseChatMode('chat')).toBe('chat')
    expect(parseChatMode('write')).toBe('write')
    expect(parseChatMode('image')).toBe('image')
    expect(parseChatMode('polish')).toBe('chat')
    expect(parseChatMode(null)).toBe('chat')
    expect(parseChatMode(undefined)).toBe('chat')
    expect(parseChatMode(42)).toBe(DEFAULT_MODE)
  })

  it('uses per-conversation storage keys', () => {
    expect(chatModeStorageKey(12)).toBe('ai-assistant.chat-mode.12')
    expect(chatModeStorageKey(null)).toBe('ai-assistant.chat-mode.new')
  })

  it('reads mode from message metadata', () => {
    expect(chatModeFromMetadata({ mode: 'write' })).toBe('write')
    expect(chatModeFromMetadata({ mode: 'image' })).toBe('image')
    expect(chatModeFromMetadata({ mode: 'chat' })).toBe('chat')
    expect(chatModeFromMetadata(null)).toBe('chat')
  })

  it('labels and placeholders cover image mode', () => {
    expect(isWritingMode('write')).toBe(true)
    expect(isImageMode(IMAGE_MODE)).toBe(true)
    expect(isCreationMode('image')).toBe(true)
    expect(isCreationMode('chat')).toBe(false)
    expect(modeLabel('image')).toBe('图片生成')
    expect(modeLabel('chat')).toBe('')
    expect(modePlaceholder('image')).toContain('图片')
    expect(modePlaceholder('chat')).toContain('发送消息')
  })
})
