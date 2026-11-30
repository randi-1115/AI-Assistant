import { describe, expect, it } from 'vitest'

import { toolDisplayName } from './tool-label'

describe('toolDisplayName', () => {
  it('keeps local tool labels', () => {
    expect(toolDisplayName('calculator')).toBe('计算器')
    expect(toolDisplayName('document_search')).toBe('文档检索')
    expect(toolDisplayName('web_search')).toBe('联网搜索')
  })

  it('parses namespaced MCP tools', () => {
    expect(toolDisplayName('mcp__demo__echo')).toBe('echo（MCP/demo）')
    expect(toolDisplayName('mcp__filesystem__read_file')).toBe(
      'read_file（MCP/filesystem）',
    )
    expect(toolDisplayName('mcp__demo__echo', 'mcp:demo')).toBe('echo（MCP/demo）')
    expect(toolDisplayName('mcp__demo_server__echo', 'mcp:demo-server')).toBe(
      'echo（MCP/demo-server）',
    )
  })

  it('labels MCP meta tools', () => {
    expect(toolDisplayName('mcp_list_resources')).toBe('MCP 资源列表')
    expect(toolDisplayName('mcp_read_resource')).toBe('MCP 读取资源')
    expect(toolDisplayName('mcp_list_prompts')).toBe('MCP Prompt 列表')
    expect(toolDisplayName('mcp_get_prompt')).toBe('MCP 获取 Prompt')
  })

  it('falls back to raw unknown names', () => {
    expect(toolDisplayName('something_else')).toBe('something_else')
  })
})
