import { describe, expect, it } from 'vitest'

import {
  parseWritingMode,
  writingModeFromMetadata,
  writingModeStorageKey,
} from './writing-mode'

describe('writing mode helpers', () => {
  it('uses per-conversation storage keys', () => {
    expect(writingModeStorageKey(12)).toBe('ai-assistant.chat-mode.12')
    expect(writingModeStorageKey(null)).toBe('ai-assistant.chat-mode.new')
  })

  it('only accepts write and falls back to chat', () => {
    expect(parseWritingMode('write')).toBe('write')
    expect(parseWritingMode('chat')).toBe('chat')
    expect(parseWritingMode('polish')).toBe('chat')
    expect(parseWritingMode(null)).toBe('chat')
    expect(parseWritingMode(undefined)).toBe('chat')
  })

  it('reads mode from message metadata', () => {
    expect(writingModeFromMetadata({ mode: 'write' })).toBe('write')
    expect(writingModeFromMetadata({ mode: 'chat' })).toBe('chat')
    expect(writingModeFromMetadata(null)).toBe('chat')
    expect(writingModeFromMetadata({})).toBe('chat')
  })
})
