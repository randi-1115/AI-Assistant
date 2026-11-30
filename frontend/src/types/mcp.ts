/** 与后端 app/schemas/mcp.py 对应。 */

export type MCPServerState = 'disabled' | 'starting' | 'ready' | 'failed' | 'stopped'

export interface MCPServerStatus {
  name: string
  state: MCPServerState
  description: string | null
  tool_count: number
  resource_count: number
  prompt_count: number
  tools: string[]
  error: string | null
}

export interface MCPStatus {
  enabled: boolean
  config_error: string | null
  servers: MCPServerStatus[]
}
