/** MCP 只读状态接口。 */

import type { MCPStatus } from '../types/mcp'
import { request } from './http'

export function getMCPStatus(): Promise<MCPStatus> {
  return request<MCPStatus>('/mcp/servers')
}
