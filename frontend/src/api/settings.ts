/** 用户设置接口。契约见 docs/API-SPEC.md。 */

import type { AppSettings, SettingsUpdatePayload } from '../types/settings'
import { request } from './http'

export function getSettings(): Promise<AppSettings> {
  return request<AppSettings>('/settings')
}

export function updateSettings(payload: SettingsUpdatePayload): Promise<AppSettings> {
  return request<AppSettings>('/settings', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}
