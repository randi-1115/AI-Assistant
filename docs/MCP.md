# MCP Stdio 客户端（P6 切片）

日期：2026-11-29

## 目标

让 Agent 通过 **MCP（Model Context Protocol）Stdio** 自主调用外部工具、读取资源、获取 prompts，同时复用现有 `Tool`/`ToolRegistry`、SSE `tool_status` 与 `tool_runs`。

本轮不做：HTTP/SSE/WebSocket 传输、OAuth/远程鉴权、插件市场、工作模式、多 Agent、`list_changed` 热更新、per-user 隔离、每轮人工确认。

## 架构

```text
FastAPI lifespan
  └─ MCPManager.start()
       ├─ 读取 backend/mcp_servers.json
       ├─ 每个 server 一个 _ServerWorker 任务
       │    ├─ 独占 mcp.client.stdio.stdio_client + ClientSession
       │    ├─ initialize → tools/list / resources/list / prompts/list
       │    └─ command queue（call_tool / read_resource / get_prompt）
       └─ 缓存 tool/resource/prompt specs

每个聊天 turn
  AgentService._build_registry()
    └─ build_default_registry(..., mcp_manager)
         ├─ 本地 Tool
         ├─ MCPTool（每个 MCP tool 一个）
         └─ mcp_list_resources / mcp_read_resource
            mcp_list_prompts / mcp_get_prompt
```

- 每个 server 的 SDK 上下文都在**专用 worker 任务**里创建/关闭，避免 anyio cancel scope 跨任务问题；请求通过 `asyncio.Queue` 串行进入 worker。
- worker 失败只标记 server `failed`，不抛进聊天；后续工具由 `is_available` 隐藏。
- `MCP_ENABLED=false` 时仍读取配置并在状态里显示 `disabled`，但不启动子进程。
- 应用启动会等待各 server 直到 `MCP_STARTUP_TIMEOUT_SECONDS`；单个失败只标记 `failed`，不会让应用起不来。首个 `npx` 启动可能较慢，必要时调大该超时。

## 配置

`backend/.env`：

```ini
MCP_ENABLED=true
MCP_SERVERS_FILE=mcp_servers.json
MCP_STARTUP_TIMEOUT_SECONDS=20
MCP_CALL_TIMEOUT_SECONDS=15
MCP_MAX_SERVERS=8
MCP_MAX_TOOLS=30
MCP_MAX_OUTPUT_CHARS=8000
MCP_MAX_RESOURCE_CHARS=6000
MCP_MAX_PROMPT_CHARS=6000
MCP_MAX_SCHEMA_CHARS=4000
```

`backend/mcp_servers.json`（复制 `mcp_servers.example.json`；真实文件已 gitignore）：

```json
{
  "mcpServers": {
    "demo": {
      "command": "${PYTHON}",
      "args": ["${BACKEND_DIR}/scripts/mcp_demo_server.py"],
      "cwd": "${BACKEND_DIR}",
      "enabled": true,
      "allowed_tools": ["echo", "add", "fail", "slow"],
      "allowed_resources": ["demo://"],
      "allowed_prompts": ["explain"],
      "timeout_seconds": 15,
      "description": "离线演示 MCP server"
    }
  }
}
```

- `allowed_*` 为空表示该 server 暴露的全部；非空时 tool/prompt 精确匹配、resource 用 URI 前缀匹配。
- `${PYTHON}` → 当前后端 `sys.executable`；`${BACKEND_DIR}` → backend 绝对路径；不做 shell 展开。
- `cwd` 相对路径按配置文件所在目录解析。
- 只替换上述占位符；命令不使用 `shell=True`。

### 真实 server（npx）

Windows：

```json
{
  "mcpServers": {
    "everything": {
      "command": "cmd",
      "args": ["/c", "npx", "-y", "@modelcontextprotocol/server-everything"],
      "enabled": true
    }
  }
}
```

Linux/macOS 可把 `command` 改为 `npx`、去掉 `/c`。首次启动可能下载依赖，必要时调大 `MCP_STARTUP_TIMEOUT_SECONDS`。

## 安全边界

- **命令只来自 operator 配置**，模型/聊天内容不能提供或修改 command/args。
- 子进程只继承安全 env allowlist（`PATH`、`SystemRoot`、`TEMP`、`USERPROFILE`、`APPDATA` 等）+ 该 server 的 `env`；不继承 `LLM_API_KEY`、`DATABASE_URL`、搜索 key。
- 强制 `PYTHONIOENCODING=utf-8` / `PYTHONUTF8=1`；协议按 UTF-8 解析，避免本机 cp936 乱码。
- server 本身是沙箱边界；有写操作/副作用的 server 必须收窄 `allowed_tools`，必要时只在本地可信环境启用。
- MCP tool 结果/资源是不可信外部数据；prompt 是外部模板但不得覆盖系统安全规则。系统提示词会明确这一点。
- manager 是进程级、工具不分用户；当前单开发用户可用，P5 认证/隔离前不得让 MCP server 暴露用户私有数据。

## 工具命名与元工具

- MCP tool → `mcp__<server>__<tool>`：小写、只含 `[a-z0-9_]`、≤64 字符；server/tool 非法字符替换、连续下划线折叠、冲突加短 hash。
- 资源/prompt 元工具：`mcp_list_resources`、`mcp_read_resource`、`mcp_list_prompts`、`mcp_get_prompt`。
- 只有 server 声明 resources/prompts capability 时才注册对应元工具。
- 输出统一截断：tool `MCP_MAX_OUTPUT_CHARS`、resource `MCP_MAX_RESOURCE_CHARS`、prompt `MCP_MAX_PROMPT_CHARS`；图片/音频/二进制只留占位，不塞 base64。
- SSE `tool_status.provider` 为 `mcp:<server>`；`tool_runs.tool_name` 记录模型可见名（如 `mcp__demo__echo`）。

## API / UI

- `GET /api/v1/mcp/servers`：只读状态（enabled/config_error/server state/tool/resource/prompt 计数/原始工具名/截断错误）；不返回 command/args/env。
- `GET /api/v1/capabilities`：`mcp=true` 表示功能已实现；是否启用看 `/mcp/servers`。
- `GET /api/v1/tools`：`MCP_ENABLED=true` 时包含 MCP 工具，`parameters` 使用 server `inputSchema`。
- 设置页：MCP 服务只读区块；聊天工具状态显示 `tool（MCP/server）` 标签。

## 本地 demo

```bash
cd backend
cp mcp_servers.example.json mcp_servers.json
# 编辑 .env：MCP_ENABLED=true
# 重启后端
```

demo server 提供：

- tools：`echo(text)`、`add(a,b)`、`fail()`、`slow(seconds)`
- resources：`demo://readme`、`demo://notes`
- prompt：`explain(topic)`

聊天示例：

```text
用 MCP 的 echo 工具说“你好”
列出 MCP 资源，然后读取 demo://readme
获取 explain prompt 并解释 MCP
```

## 测试

```bash
cd backend
.venv/Scripts/python.exe -m pytest tests/unit/test_mcp_*.py
.venv/Scripts/python.exe -m pytest tests/integration/test_mcp_agent_api.py
```

- 单元/集成测试使用 `tests/fixtures/mcp/fake_server.py` + `sys.executable`，离线、不依赖 Node。
- fake server 与 demo server 都是 FastMCP，协议路径一致。

## 错误码

| code | 含义 |
|---|---|
| `mcp_server_unavailable` | server 未就绪/进程退出 |
| `mcp_tool_error` | server 返回 `isError` 或 JSON-RPC 错误 |
| `mcp_protocol_error` | 响应/方法不符合协议 |
| `mcp_resource_not_allowed` | URI 不在 `allowed_resources` 前缀内 |
| `mcp_prompt_not_allowed` | prompt 不在 `allowed_prompts` 内 |
| `mcp_tool_not_allowed` | 工具不在 `allowed_tools` 内（防御性检查） |
| `timeout` | 注册表/worker 超时 |

## 已知边界

- 无 per-message 授权开关；由配置和 allowlist 控制。
- 无 `list_changed` 热更新；修改 server 工具/配置后需重启后端。
- 无自动重启；server 失败后在 `/mcp/servers` 显示 `failed`，重启后端恢复。
- manager/工具是进程级；多用户隔离未实现。
- MCP 调用受 `TOOL_TIMEOUT_SECONDS` 全局上限；需要更长时同时调整 `TOOL_TIMEOUT_SECONDS` / `AGENT_TOTAL_TIMEOUT_SECONDS`。
- 官方 `mcp` SDK 版本升级需重跑 MCP 单测/集成测试。
