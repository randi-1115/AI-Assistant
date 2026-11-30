/** 工具名展示：本地工具中文标签 + MCP 命名空间解析。 */

const LOCAL_LABELS: Record<string, string> = {
  calculator: '计算器',
  document_search: '文档检索',
  web_search: '联网搜索',
}

const META_LABELS: Record<string, string> = {
  mcp_list_resources: 'MCP 资源列表',
  mcp_read_resource: 'MCP 读取资源',
  mcp_list_prompts: 'MCP Prompt 列表',
  mcp_get_prompt: 'MCP 获取 Prompt',
}

export function toolDisplayName(name: string, provider?: string | null): string {
  const local = LOCAL_LABELS[name]
  if (local) return local
  const meta = META_LABELS[name]
  if (meta) return meta
  const match = /^mcp__(.+?)__(.+)$/.exec(name)
  if (match) {
    const server = provider?.startsWith('mcp:') ? provider.slice(4) : match[1]
    return `${match[2]}（MCP/${server}）`
  }
  return name
}
