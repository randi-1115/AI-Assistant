/** 与后端 app/schemas/settings.py 对应。 */

export interface AppSettings {
  memory_enabled: boolean
  memory_total: number
  memory_active: number
}

export interface SettingsUpdatePayload {
  memory_enabled: boolean
}
