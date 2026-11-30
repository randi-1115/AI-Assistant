# Agent 工具协议与执行契约

## 分层

- **P1 能力层**：文件 RAG（`rag/`）与联网搜索（`search/`）保留原有业务逻辑，并封装成 `document_search`、`web_search` 工具。
- **P2 编排层**：`app/services/agent_service.py` 负责模型自主决定调用哪些工具。
- **统一入口**：`app/services/chat_service.py` 的 `ChatService.run_turn` 负责 `message_start/message_end`、异常归一化、引用校验与落库；两种模式只是可替换的执行器。

工具是否启用由后端配置决定，不再由请求选择：
- `TOOLS_ENABLED` 非空：走工具循环，模型按工具 schema 决定本轮是否调用、调用哪个；
- `TOOLS_ENABLED` 为空且没有可用 MCP 工具：回落 P1 预检索路径；
- `MCP_ENABLED=true` 且有可用 MCP 工具：即使 `TOOLS_ENABLED` 为空也走工具循环（两者独立）；
- 带附件时先做 P1 确定性预检索并把片段注入提示词，同时保留 `document_search` 供模型补充；
- `search_mode=auto` 只授权 `web_search`，是否真的搜索由模型判断。

## 工具契约（`app/tools/base.py`）

```python
class Tool(ABC, Generic[ArgsT]):
    name: ClassVar[str]
    description: ClassVar[str]
    args_model: ClassVar[type[ArgsT]]      # Pydantic，extra="forbid"
    timeout_seconds: float | None = None   # None = 全局上限
    max_output_chars: int | None = None
    def is_available(context) -> bool
    def unavailable_reason(context) -> str | None
    async def run(args, context) -> ToolResult
```

- `ToolContext`：user_id、conversation_id、本轮 attachment_ids、request_id、session_factory。
- `ToolResult`：status（success/empty/unavailable）、content（回填模型）、message、sources、data。
- 工具可预期失败抛 `ToolError`；注册表统一转换，不把异常送进聊天流。

## 注册表与状态映射（`app/tools/registry.py`）

- 白名单 + 运行时 enable/disable；参数校验；单工具超时；输出截断。
- 统一结果 `ToolExecution`，永不上抛（`CancelledError` 除外）。

| ToolExecution.status | SSE `tool_status` | `tool_runs.status` |
|---|---|---|
| success | done | success |
| empty | empty | success |
| unavailable | unavailable | failed（`error_code=tool_unavailable`） |
| failed | failed | failed |
| timeout | failed（`error_code=timeout`） | timeout |

- `tool_runs` 只写终态；`input_json`/`output_summary` 是摘要。
- 工具消息不写入 `messages`；后续轮次不重放工具上下文（P3 边界）。

## MCP 工具适配（P6 切片）

- MCP server 由 operator 的 `backend/mcp_servers.json` 配置；每个 server 一个 worker 任务独占 Stdio 会话，调用串行。
- MCP tool 适配成同一个 `Tool`：
  - 名称 `mcp__<server>__<tool>`（<=64 字符、只含 `[a-z0-9_]`，冲突加短 hash）；
  - `definition().parameters` 直接使用 MCP server 的 `inputSchema`；
  - 输出统一走 `ToolResult`，`data.provider = "mcp:<server>"`；
  - 调用超时/输出截断/错误映射/SSE `tool_status`/`tool_runs` 与本地工具一致。
- 资源/prompt 通过固定元工具暴露：
  - `mcp_list_resources` / `mcp_read_resource`
  - `mcp_list_prompts` / `mcp_get_prompt`
- 只有 server 声明 resources/prompts capability 时才注册对应元工具；资源 URI 前缀和 prompt 名称受 `allowed_*` 约束。
- MCP 调用同样计入 `AGENT_MAX_TOOL_CALLS` / `AGENT_TOTAL_TIMEOUT_SECONDS`；单工具受 `TOOL_TIMEOUT_SECONDS` 全局上限约束。
- 错误码：`mcp_server_unavailable`、`mcp_tool_error`、`mcp_protocol_error`、`mcp_resource_not_allowed`、`mcp_prompt_not_allowed`。
- MCP 的 `isError` 结果作为 `mcp_tool_error` 回填；传输/进程失败标记 server `failed`，后续工具隐藏，不阻塞聊天。

## 有界循环（`app/services/agent_service.py`）

- `AGENT_MAX_TOOL_CALLS`：单轮**总执行次数**（不是步数）。
- `AGENT_TOTAL_TIMEOUT_SECONDS`：整轮预算；每步 provider 调用用剩余预算收紧。
- 模型一次请求多个工具时逐个执行；每个 `tool_call.id` 都必须有 tool 消息回应。
- 工具失败/参数错误/未知工具/超预算都回填错误，模型决定下一步。
- 达到上限或总超时：追加一次无工具收口调用，并在回答末尾说明原因。
- `asyncio.CancelledError` 永远向上传播。
- 模型不支持原生 tool calling 时走结构化 JSON 协议兜底；工具结果用带边界的 `user` 消息回填。

## 执行器事件契约

`_run_p1` 与 `_run_agent` 共同遵守：
- 只在 `message_start` 之后调用；
- 只 yield `token` / `tool_status` / `source`；
- 可修改 `TurnState`（chunks/usage/finish_reason/status/sources/tool_statuses/steps/tool_calls/limit_reached）；
- 不负责 `message_start/message_end`、引用校验、落库；
- 工具名/参数摘要/耗时/错误码通过 `tool_status` 暴露；终态写入 `metadata_json.tool_statuses`。

## 安全边界

- 工具白名单，不执行任意 Shell/代码/本地路径。
- **MCP 例外**：Stdio 启动的是 operator 在 `mcp_servers.json` 里显式配置、allowlist 允许的外部进程；命令/参数绝不来自模型或聊天内容，不使用 `shell=True`，子进程只继承安全环境变量 allowlist。server 本身是沙箱边界；有副作用的工具必须收窄 `allowed_tools`。
- `calculator` 用 AST 白名单求值，不使用 `eval/exec`。
- `document_search` 只检索本轮 `attachment_ids`，`file_ids` 只能收窄。
- `web_search` 只在用户打开联网搜索（`search_mode=auto`）时暴露。
- 网页/文件内容视为不可信数据，只能作为参考，不能覆盖系统指令；MCP 工具结果/资源同样是不可信数据，MCP prompt 是外部模板但不得覆盖系统安全规则。
- MCP manager 是进程级、不分用户；当前单开发用户可用，P5 认证/隔离前不得让 MCP server 暴露用户私有数据。

## Mock 标记

`LLM_PROVIDER=mock` 时，在用户消息里写：

```text
__mock_tool__calculator {"expression":"(1+2)*3"}
__mock_tool__mcp__demo__echo {"text":"hi"}
```

- 每行一个标记，按顺序确定性推进多步；
- 只在本次请求暴露了 tools 时生效；
- 非法 JSON/未知工具会走真实的失败回填路径。

## 评测

```bash
cd backend
.venv/Scripts/python.exe scripts/eval_p2.py --mode mock
.venv/Scripts/python.exe scripts/eval_p2.py --mode real
```

用例与结果见 `docs/P2-EVALUATION.md`；脚本为 `scripts/eval_p2.py`，用例为 `tests/fixtures/eval/p2_cases.jsonl`。
