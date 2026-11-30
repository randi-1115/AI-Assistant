/** 记忆接口。本轮只提供“清空全部记忆”。 */

import type { MemoryClearResult } from '../types/memory'
import { request } from './http'

export function clearMemories(): Promise<MemoryClearResult> {
  return request<MemoryClearResult>('/memories', { method: 'DELETE' })
}
