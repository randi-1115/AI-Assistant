# API 设计草案

统一前缀：`/api/v1`。以下为建议契约，正式编码前同步维护 Pydantic 与 TypeScript 类型。

## 通用规则

- 普通请求与响应使用 JSON；上传使用 `multipart/form-data`。
- 普通错误格式：`{"error":{"code":"...","message":"...","request_id":"..."}}`。
- 资源 ID 首版可用整数，也可在 API 层统一转换为字符串；不要在同一 API 中混用类型。
- 所有资源查询都必须检查当前用户归属。第一阶段本地单用户以固定开发用户运行；不等同于已完成多用户安全认证。
- 分页参数：`page` 从 1 开始，`page_size` 默认 20，服务端设置最大值。

## 系统

### `GET /health`
返回应用存活状态与版本；不要暴露密钥或数据库凭据。数据库探活可单独返回依赖状态。

### `GET /api/v1/capabilities`
返回当前启用功能及模型能力，例如：

```json
{
  "text_chat": true,
  "streaming": true,
  "vision": true,
  "tool_calling": true,
  "web_search": true,
  "document_qa": true,
  "image_generation": false,
  "memory": true,
  "mcp": true
}
```

`vision=true` 仅表示后端配置了 `LLM_VISION_MODEL`；`image_generation=true` 仅表示 `IMAGE_PROVIDER` 已配置且模型/密钥齐全。二者都不代表上游一定可用，真实可用性以实测为准。

`memory=true` 表示记忆功能已实现；用户是否开启由 `GET /api/v1/settings` 的 `memory_enabled` 决定，而不是由 capabilities 决定。`mcp=true` 表示 MCP 功能已实现；是否启用、有哪些 server 由 `GET /api/v1/mcp/servers` 反映。

以上仅是返回结构示例，不代表任何未配置服务当前可用。`web_search` 按后端是否配置了 Tavily/SerpApi 的 API Key 返回；未配置时为 `false`，前端应据此禁用联网搜索开关。

`tool_calling` 由当前模型 provider 推导（mock/deepseek 现在为 `true`）。工具能力由后端按 `TOOLS_ENABLED` 自动装配，前端不再暴露"工具模式"开关；模型不支持原生 tool calling 时，服务端会走结构化输出兜底。

### `GET /api/v1/tools`

只读工具清单，用于调试与后续前端展示。**不执行任何工具**，也不返回用户数据。

```json
{
  "tools": [
    {
      "name": "calculator",
      "description": "计算数学表达式……",
      "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"], "additionalProperties": false},
      "timeout_seconds": 2.0,
      "available": true,
      "unavailable_reason": null
    }
  ]
}
```

- 列出 `TOOLS_ENABLED` 白名单内的本地工具；`MCP_ENABLED=true` 时还包含 MCP 工具（命名 `mcp__<server>__<tool>`）和资源/prompt 元工具。`TOOLS_ENABLED` 与 `MCP_ENABLED` 相互独立。
- `parameters` 是 JSON Schema：本地工具由 Pydantic 生成，MCP 工具使用 server 的 `inputSchema`。
- `available` 是当前配置下的可用性（例如未配置搜索 key 时 `web_search` 为 `false`，MCP server 未就绪时对应工具为 `false`），不可用时 `unavailable_reason` 说明原因。
- 没有工具执行端点：工具调用由服务端 agent 循环决定，不通过 HTTP 暴露。

### `GET /api/v1/mcp/servers`

只读 MCP server 状态；不返回 command/args/env 等可能包含本地路径或密钥的配置。

```json
{
  "enabled": true,
  "config_error": null,
  "servers": [
    {
      "name": "demo",
      "state": "ready",
      "description": "离线演示 MCP server",
      "tool_count": 4,
      "resource_count": 2,
      "prompt_count": 1,
      "tools": ["echo", "add", "fail", "slow"],
      "error": null
    }
  ]
}
```

- `state`：`disabled`、`starting`、`ready`、`failed`、`stopped`。
- `MCP_ENABLED=false` 时仍可读取配置并展示 `disabled` server；不启动子进程。
- 没有 MCP 启停/编辑/执行端点；配置在 `backend/mcp_servers.json`，工具调用由 Agent 循环完成。

## 会话和消息

### `POST /api/v1/conversations`
创建会话。请求 `{"title":"新对话"}`，title 可省略，默认“新对话”。响应返回 id、title、created_at、updated_at。

### `GET /api/v1/conversations?keyword=&page=1&page_size=20`
按更新时间倒序返回当前用户的会话；keyword 搜索标题，必要时后续扩展为消息内容搜索。

### `GET /api/v1/conversations/{conversation_id}`
获取会话元数据。

### `PATCH /api/v1/conversations/{conversation_id}`
修改标题：`{"title":"新的标题"}`。

### `DELETE /api/v1/conversations/{conversation_id}`
删除会话及其消息。附件是否随会话删除要按产品规则实现；首版建议删除关联记录并清理无引用文件/文档块。

### `GET /api/v1/conversations/{conversation_id}/messages?before_id=&limit=50`
按时间顺序返回消息。长对话可按游标分页。

### `POST /api/v1/conversations/{conversation_id}/messages/stream`
请求示例：

```json
{
  "content": "写一篇 300 字的关于秋天的散文",
  "attachment_ids": [123],
  "mode": "write",
  "search_mode": "off"
}
```

`mode` 允许值：`chat`、`write`、`polish`、`summarize`、`translate`、`brainstorm`、`study`；**本轮只有 `chat` 和 `write` 有实际行为**。`write` 是单一“帮我写作”模式，覆盖文章创作、润色、续写、大纲生成、总结五类意图（由用户输入决定，不再分子模式）；翻译本轮不做。其他 mode 会被校验但不改变提示词，按基础聊天处理。`write` 会写入用户消息 `metadata_json.mode`，`regenerate` 自动继承；写作模式走 P1 路径、禁用 Agent/MCP 工具，但附件 RAG 和联网搜索仍可用。

`search_mode` 为 `auto` 或 `off`，**默认 `off`**：只有用户显式打开联网搜索时才把问题发送给第三方搜索服务。`auto` 需要后端配置 `SEARCH_PROVIDER` 与对应 API Key；未配置、超时、鉴权失败或空结果都不会中断聊天，只会通过 `tool_status` 和提示词明确告知，不伪造来源。长期记忆**默认开启**：服务端会按相关性/重要度注入已有记忆，并在回答结束后异步提炼新记忆；用户在设置页关闭后停止注入与提炼。该请求保存用户消息，并通过 SSE 返回助手回复。

工具是否可用由后端配置决定（`TOOLS_ENABLED`），不再由请求指定：
- `TOOLS_ENABLED` 非空时走工具循环，模型按工具 schema 决定本轮是否调用 `calculator` / `document_search` / `web_search`。
- `TOOLS_ENABLED` 为空时回落 P1 预检索路径。
- `search_mode=auto` 只**授权**联网搜索：此时才向模型暴露 `web_search`，是否真的搜索由模型判断；`off` 时工具不可见，模型调用会被拒绝并回填失败。
- 带附件的轮次先做确定性预检索并把片段注入提示词，同时保留 `document_search` 供模型补充检索。
- 工具调用有 `AGENT_MAX_TOOL_CALLS` 次数上限与 `AGENT_TOTAL_TIMEOUT_SECONDS` 总超时；工具失败、参数错误、未知工具都会作为 tool 结果回填模型后继续，不中断聊天。
- 模型不支持原生 tool calling 时，服务端走结构化 JSON 协议兜底，对外事件格式不变。
- 重新生成没有请求体，`search_mode` / 附件 / `mode` 从最后一条用户消息的 `metadata_json` 继承；写作模式重新生成仍禁用 Agent/MCP 工具，普通聊天按当前配置决定工具能力。

`content` 现在允许为空字符串，但**必须至少带一个 `attachment_ids`**（“只发图不打字”）；`mode=image` 时 `content` 仍是必填提示词。

`attachment_ids` 只接受当前用户自己的文件，去重后最多 10 个；**只有这些文件参与本轮检索**（`document_search` 也只能检索这些文件），不携带附件时不启用 RAG。附件属于其他会话、不存在或不属于当前用户时返回 404；文件已解析失败时不会阻断聊天，只会跳过检索并在提示词中说明资料不足。

图片附件（`kind=image`）不参与文本 RAG：普通/写作模式下会缩放后作为视觉消息发给模型，历史图片只回溯最近 `VISION_HISTORY_TURNS` 轮、最多 `VISION_MAX_IMAGES_PER_REQUEST` 张；带图的轮次禁用 Agent/MCP 工具，仍走 P1（可选联网搜索）。`mode=image` 时附件只接受图片，作为图片生成的参考图，最多 `IMAGE_MAX_REFERENCE_IMAGES` 张；文档附件返回 422。

SSE 事件约定：

```text
event: message_start
data: {"user_message_id":"...","assistant_message_id":"..."}

event: tool_status
data: {"tool":"web_search","status":"running","call_id":"call_1","arguments_summary":"query=\"最近的 AI 新闻\""}

event: source
data: {"kind":"file","file_id":123,"chunk_index":4,"title":"报告.pdf","url":null,"section_title":"第 2 页","snippet":"……","score":0.87,"excerpt_number":1,"citation_label":"[资料 1]"}

event: source
data: {"kind":"web","title":"示例标题","url":"https://example.com/a","snippet":"网页摘要","published_date":"2026-11-12","domain":"example.com","score":0.83}

event: tool_status
data: {"tool":"web_search","status":"done","message":"已通过 tavily 找到 3 条结果","provider":"tavily","call_id":"call_1","arguments_summary":"query=\"最近的 AI 新闻\"","duration_ms":2310,"error_code":null}

event: token
data: {"text":"这是一段"}

event: message_end
data: {"finish_reason":"stop","usage":{"input_tokens":0,"output_tokens":0}}
```

图片生成模式额外发送：

```text
event: image_status
data: {"status":"running","message":"正在生成图片…"}

: keepalive

event: image
data: {"file_id":321,"mime_type":"image/png","width":2048,"height":2048,"revised_prompt":"一只猫","index":0}

event: image_status
data: {"status":"done","count":1}
```

`image_status=running` 是瞬态事件；终态由 `image` / `message_end` / `error` 表达。生成期间每 10 秒发一个 SSE 注释行 `: keepalive`，前端解析器必须忽略注释。助手消息的 `metadata_json.images` 保存与 `image` 事件相同的条目，刷新历史后据此渲染画廊；图片本身通过 `GET /files/{file_id}/content` 读取。图片模式的助手正文是简短说明（如“已生成 1 张图片。”）。

图片生成错误码：`image_generation_unavailable`（未配置）、`image_quota_exceeded`（每日额度，429）、`image_auth_failed`、`image_rate_limited`（429）、`image_timeout`（504）、`image_upstream_error`（上游失败/结果非法）、`capability_not_supported`（未启用视觉）。请求体不合法（空提示词、文档附件）在开流前返回 422 普通 JSON 错误。

`source` 默认在 `message_start` 之后、首个 `token` 之前逐条发出，顺序即检索排名：文件来源在前。带附件时的预检索来源在首个 token 前发出；工具（`document_search` / `web_search`）产生的来源在工具执行完成后立即发出，因此可能出现在 `token` 之间。重复来源只发一次，文件片段按 `(file_id, chunk_index)` 去重并全局连续编号。文件来源没有下载端点，`url` 固定为 `null`；联网来源 `url` 必填，并携带 `domain`、规范化后的 `published_date` 与本地排序分数 `score`。文件来源的 `excerpt_number` / `citation_label` 对应提示词里的 `[资料 N]`，只返回实际进入提示词的片段。助手消息的 `metadata_json.sources` 保存同一批来源，`metadata_json.tool_statuses` 保存工具终态（`done`/`empty`/`unavailable`/`failed`），`metadata_json.citation_report` 记录回答中 `[资料 N]` 的引用校验结果；走工具循环时 `metadata_json.agent` 记录 `steps` / `tool_calls` / `limit_reached`；注入记忆时 `metadata_json.memory` 记录 `{ "ids": [...], "count": N }`；刷新历史后可恢复展示。`running` 只是流式瞬态事件，不落库。搜索失败或空结果时不会产生 web `source`。

`tool_status` 在 agent 模式下会按工具调用逐个出现，字段：
- `call_id`：本轮调用 id，`running` 与终态配对；
- `arguments_summary`：参数摘要（已截断，不是完整 JSON）；
- `duration_ms`：执行耗时；
- `error_code`：失败原因，例如 `invalid_arguments`、`unknown_tool`、`tool_budget_exceeded`、`timeout`、MCP 的 `mcp_server_unavailable` / `mcp_tool_error` / `mcp_protocol_error` / `mcp_resource_not_allowed` / `mcp_prompt_not_allowed`，以及工具自定义 code。
超时统一用 `status="failed"` + `error_code="timeout"` 表示。`tool_runs` 表记录每次工具执行的终态（`success`/`failed`/`timeout`），不写 `running`。MCP 工具名形如 `mcp__demo__echo`，终态事件 `provider` 为 `mcp:demo`。

`tool_budget_exceeded` 只在**模型一次响应请求的调用数超过剩余预算**时出现；恰好用完 `AGENT_MAX_TOOL_CALLS` 不会出现该错误码，而是结束循环、追加一次无工具收口调用，并在回答末尾说明原因；助手 metadata 的 `agent.limit_reached` 会记录该情况。

上述 token 数字是协议示例；若供应商不返回用量，应省略或返回 `null`，不可伪造。错误以 `event: error` 发出，并尽可能保存已有部分内容及中断状态。浏览器停止生成时应取消上游流请求。

### `POST /api/v1/conversations/{conversation_id}/regenerate`
对该会话最后一条助手回答重新生成。若用户编辑旧问题后重发属于后续增强，可再增加编辑消息接口。

## 文件

### `POST /api/v1/files/upload`
`multipart/form-data` 字段：`file` 必填，可选 `conversation_id`。成功返回 `201`：

```json
{
  "file_id": 12,
  "original_name": "报告.pdf",
  "mime_type": "application/pdf",
  "kind": "document",
  "size_bytes": 123456,
  "parse_status": "ready",
  "supported_for_qa": true,
  "error_message": null
}
```

文档支持 PDF、DOCX、TXT、MD/RST、CSV/JSON/YAML/TOML/INI/XML/HTML/CSS 与常见代码文本扩展名，单文件默认上限 20MB。

**图片（P4）** 支持 PNG/JPEG/WebP/GIF，单张默认上限 10MB：上传时用 Pillow 真正解码校验魔数与格式（扩展名不符、损坏图、SVG/BMP 一律 415），像素数超过 `VISION_MAX_IMAGE_PIXELS` 拒绝。图片 `kind=image`、`parse_status=ready`、`supported_for_qa=false`，不切块；未配置视觉或生图服务时返回 `400 capability_not_supported`。验证真实文件类型、大小和扩展名；存储名由服务器生成，用户文件名不参与磁盘路径。

解析在上传请求内同步完成：返回时 `parse_status` 已是 `ready` 或 `failed`。内容无法解析（空文本、扫描版 PDF、损坏文档）返回 `201` 且 `parse_status="failed"`、`error_message` 说明原因，文件保留供用户查看状态；扩展名/真实类型不匹配或超限则直接拒绝，不落库。

错误码：`413 file_too_large`、`415 unsupported_file_type`、`415 invalid_file_content`、`422 invalid_file_name`、`404 conversation_not_found`。

### `GET /api/v1/files/{file_id}`
读取文件元数据与解析状态，返回 `file_id`、`conversation_id`、`original_name`、`mime_type`、`kind`、`extension`、`size_bytes`、`parse_status`、`supported_for_qa`、`error_message`、`created_at`；不返回 `storage_key` 或服务器物理路径。不存在或不属于当前用户均返回 404。

### `GET /api/v1/files/{file_id}/content`
内联返回图片字节（`kind` 为 `image` 或 `generated`），用于消息缩略图、生成结果画廊与下载。响应头带 `X-Content-Type-Options: nosniff`、`Content-Disposition: inline`、`Cache-Control: private, max-age=86400`。不存在/不属于当前用户返回 404；文档返回 `415 unsupported_file_type`，绝不在这个端点暴露文档正文。

### `DELETE /api/v1/files/{file_id}`
先检查归属，删除文件元数据、关联分块与服务器文件，返回 `204`。删除会话时，其附件、分块与磁盘文件会级联删除。

## 记忆与设置（P3 简化版）

P3 只做长期记忆 + 设置页开关；没有自定义指令、记忆列表、单条编辑/删除。

### `GET /api/v1/settings`
返回：

```json
{ "memory_enabled": true, "memory_total": 3, "memory_active": 3 }
```

- 长期记忆**默认开启**：没有 `user_settings` 行也返回 `true`；GET 是只读的，不会创建行。
- `memory_total` / `memory_active` 是当前用户的记忆条数，用于设置页展示。

### `PATCH /api/v1/settings`

```json
{ "memory_enabled": false }
```

- 只接受 `memory_enabled`；空 body 原样返回当前设置。
- 关闭后停止注入与后台提炼，**不删除**已保存记忆。
- 重新开启后旧记忆恢复注入。

### `DELETE /api/v1/memories`
清空当前用户的全部记忆（活跃 + 停用），返回：

```json
{ "deleted": 6 }
```

前端需二次确认。没有 `GET /memories`、`POST /memories`、单条 `PATCH/DELETE`。

### 记忆提炼与注入

- 默认开启；关闭后不注入、不提炼。
- 每轮回答结束后检查：至少累计 2 条新用户消息、且距上次提炼 ≥60 秒，才额外调用一次模型。
- 每次最多新增 3 条；每个用户最多 100 条活跃记忆；达到上限后自动提炼静默跳过。
- 注入策略：最多 3 条高重要度记忆（importance ≥ 0.7）保底 + 最多 2 条关键词相关记忆；总量受 1200 字符预算限制。
- 只保存稳定偏好/目标/项目/事实；不保存整段对话、凭据或助手自己的话。
- 提炼失败只记日志，不产生 SSE 错误，不影响聊天。

## 未来接口（不进入首版）

- 账号注册、登录、登出、刷新 token。
- 用户自定义模型与多供应商配置 UI。
- 语音、图片生成、代码沙箱、云端同步、知识库管理界面。

这些接口只有在对应产品需求确认后再定，不先制造没有使用场景的 API。
