# 项目进度笔记

> 目的：减少每次从头翻代码。改功能前先看这里，再按需深入具体文件。
> 最后更新：2026-12-05

## 当前阶段

| 阶段 | 状态 |
|---|---|
| P0 会话/流式/落库 | 已完成 |
| P1 文件 RAG + 联网搜索 | 已完成 |
| P1.5 检索质量加固 | 已完成（有已知边界） |
| P2 Agent 工具循环 | 已完成 |
| P3 记忆/设置（简化版） | 已完成（自定义指令/记忆列表未做） |
| P3 帮我写作模式 | 已完成（文章/润色/续写/大纲/总结） |
| P4 图片理解 + 图片生成 | 已完成（文生图/参考图改图；语音未做） |
| P6 MCP Stdio 切片 | 已完成（tools/resources/prompts；HTTP/插件/工作模式未做） |

产品定位：豆包式网页版个人 AI 助手（视频除外）+ Agent 工程作品。

## 2026-12-05 P4 多模态

- **图片理解**：常规聊天 / 帮我写作可上传 PNG/JPEG/WebP/GIF，模型看图回答；支持只发图不打字。理解侧用 `deepseek-flash`（复用主 key），`LLM_VISION_MODEL` 留空即禁用。视觉地址/密钥可单独配（`LLM_VISION_BASE_URL/API_KEY`），换供应商不改代码。
- **图片生成**：输入框新增「图片生成」chip（`mode=image`），与“帮我写作”同形态；文生图 + 1–4 张参考图改图，供应商为火山方舟 Seedream（`IMAGE_PROVIDER=volcengine`）。没有方舟 key 时可设 `IMAGE_PROVIDER=mock` 跑通 UI。生成结果落盘为 `kind=generated` 附件，SSE 用 `image_status`/`image`/`keepalive`，消息 metadata 存 `images`。
- **数据**：迁移 `e3f4a5b6c7d8` 给 `attachments` 加 `kind`（`document|image|generated`）；图片不切块、不进文本 RAG；`supported_for_qa` 只在文档 ready 时为真。
- **上传/读取**：图片用 Pillow 真实解码校验（拒绝 SVG/BMP、伪造扩展名、超像素）；新增 `GET /files/{id}/content` 内联返回图片字节（归属校验 + nosniff），文档访问该端点返回 415。
- **限制**：单次最多 4 张、只回溯最近 2 轮用户图片、送模型前缩放到最长边 1568；生图每用户每日默认 20 张；图片+工具不混用（带图轮次 `agent_mode=off`，仍可用联网搜索）。
- **测试**：后端 unit 429、integration 138 全绿；前端 42、type-check、build 通过；`eval_p4.py --mode mock` 3/3；`--mode real` 三项真实通过（视觉约 4–6s，Seedream 2K 文生图约 19s，`doubao-seedream-5-5-261028`，b64_json 返回 2048×2048 PNG）；参考图改图也已用真实 API 单独验证通过（`image` 数组 + data URL）。
- **配置坑**：`IMAGE_BASE_URL` 只写 API 根（`https://ark.cn-beijing.volces.com/api/v3`）。写成完整 `/images/generations` 会重复拼接导致方舟 500；适配器现在会自动去掉重复后缀。
- **已知边界**：生图模式不做“继续改同一张”的多轮上下文、LLM 改写提示词；语音顺延 P4b。

## 2026-11-30 帮我写作模式

- **交互**：输入框工具栏“+ 帮我写作”进入写作模式，显示蓝色 `帮我写作 ×` chip，占位符“输入主题和写作要求”；点 × 回普通对话。不是四种子模式菜单。
- **实现**：`mode=write`；`creation_modes.WRITING_MODE_PROMPT` 覆盖文章创作/润色/续写/大纲生成/总结五类意图；`get_system_prompt("write")` 追加模板；现有 Provider/SSE/上下文复用。
- **工具**：写作模式 `agent_mode=off`，不暴露 Agent/MCP；附件 RAG、联网搜索开关仍可用。
- **持久化**：模式按会话存 localStorage（`ai-assistant.chat-mode.<id>`），并写用户消息 `metadata_json.mode`；重新生成继承。
- **兼容**：`polish/summarize/translate/brainstorm/study` 枚举保留但无模板；翻译本轮明确不做。
- **测试**：新增 `test_writing_mode.py`、`test_writing_mode_api.py`、`writing-mode.test.ts`；验证由用户自行执行。

## 2026-11-29 P6 切片：MCP Stdio 客户端

- **范围**：官方 `mcp` SDK Stdio 客户端；tools/resources/prompts 适配成现有 `Tool`；每个 server 一个 worker 独占会话；离线 FastMCP demo；设置页只读状态。
- **配置**：`backend/mcp_servers.json`（Claude Desktop `mcpServers` 风格，已 gitignore）；`MCP_ENABLED` 默认 false；per-server `allowed_tools/resources/prompts`；`${PYTHON}` / `${BACKEND_DIR}` 占位符。
- **安全**：命令/参数只来自 operator 配置；不继承 LLM/DB/search 密钥；子进程强制 UTF-8；工具结果/资源不可信，prompt 模板不得覆盖系统规则。
- **命名**：`mcp__<server>__<tool>`；资源/prompt 元工具 `mcp_list_resources` / `mcp_read_resource` / `mcp_list_prompts` / `mcp_get_prompt`。
- **接入**：`TOOLS_ENABLED` 只控制本地工具，`MCP_ENABLED` 独立；只有 MCP 工具时也走 agent 循环；仍复用 ToolRegistry、SSE `tool_status`、`tool_runs`。
- **API/UI**：`GET /api/v1/mcp/servers`（只读）；`capabilities.mcp=true`；`/tools` 包含 MCP；设置页 MCP 状态区块；聊天工具标签显示 `MCP/<server>`。
- **测试**：后端 unit 396、integration 117；前端 34；`eval_p2.py --mode mock` 2/2；`mcp` 1.30.0。
- **已知边界**：无 per-message 授权、HTTP 传输、`list_changed` 热更新、per-user 隔离；manager 是进程级，P5 前不得暴露用户私有数据。

## 2026-11-28 P3 简化版记忆与设置

- **范围**：长期记忆自动提炼 + 相关性/重要度注入；设置页只有记忆开关、条数、清空全部。创作模式、自定义指令、记忆列表/单条编辑删除均未做。
- **默认开启**：没有 `user_settings` 行也视为开启；这是用户明确要求，偏离原路线图的“默认关闭”。设置页明确提示可关闭/清空。
- **数据**：迁移 `d2e3f4a5b6c7` 新增 `user_settings`、`user_memories`；`content_hash` 唯一索引做精确去重；`source_conversation_id` 随会话删除置空。
- **提炼**：回答结束后 `BackgroundTasks` 检查；至少 2 条新用户消息、≥60 秒才调用模型；每次最多 3 条；失败只记日志，不推进游标。
- **注入**：最多 3 条高重要度（≥0.7）保底 + 最多 2 条关键词相关；总预算 1200 字符；只把 `memory.ids/count` 写进助手 metadata，不增加聊天 UI。
- **API**：`GET/PATCH /api/v1/settings`、`DELETE /api/v1/memories`；`/capabilities` 的 `memory=true`。
- **测试**：后端 unit 372、integration 113 全绿；前端 `npm test` 29、type-check、build 全通过；`eval_p2.py --mode mock` 2/2。
- **P2 测试债**：修复 `test_agent_chat_api.py`、`test_chat_search_api.py`（先关闭工具再测 P1 搜索路径）、`eval_p2.py` 的过时 `agent_mode`。

## 2026-11-26 前端修复与 UI 优化

- **新会话首条消息卡在「正在生成…」、需要刷新才出结果**：`create()` 设置 `currentId` 会触发 `ChatView` 的 `watch(currentId)`，与首次发送竞态；`loadMessages` 清空并替换了临时消息，流式 token 写进了已被替换的对象。
- 修复（`frontend/src/stores/chat.ts`）：`loadMessages` 在 `streaming=true` 时直接返回；`sendMessage` 开始时清掉 `loading`。type-check 通过。
- **UI 优化**：
  - 左侧会话栏支持折叠成 68px 图标栏，状态持久化在 `localStorage`（`ai-assistant.sidebar-collapsed`）。
  - 输入框改为 ChatGPT 风格圆角卡片：圆形附件/发送按钮、联网搜索胶囊、textarea 自动增高。
  - 助手回答去掉外框，改为全宽正文；代码块增加语言标签和复制按钮（`utils/markdown.ts` + `MessageBubble.vue` 事件委托）。
  - `npm run type-check` / `npm run build` 均通过。

## 2026-11-25 本轮改动

- 移除前端「工具模式」开关和请求字段 `agent_mode`。
- 后端改为：`TOOLS_ENABLED` 非空即走 P2 工具循环，由模型通过 function calling 决定是否调用工具；配置为空时回落 P1 预检索。
- 保留前端「联网搜索」开关：它只授权 `web_search`，是否真的搜由模型判断。
- 附件改为混合检索：始终执行 P1 确定性预检索并注入提示词 + 发送 `source`，同时保留 `document_search` 供模型补充。
- 本阶段不新增执行工具；`note tool` 按项目进度笔记处理（本文件）。
- 测试与评测本轮未运行，测试文件同步留待下一轮（详见 `docs/P2-EVALUATION.md` 与各测试文件）。

## 关键文件地图

### 后端（`backend/app/`）

| 位置 | 作用 |
|---|---|
| `services/chat_service.py` | **统一聊天入口**：准备消息、mode 接线、选择 P1/agent 执行器、SSE 事件、引用校验、落库、自动标题 |
| `services/agent_service.py` | P2 工具循环：原生 function calling + 结构化 JSON 兜底、预算、来源去重 |
| `tools/base.py` | `Tool` 抽象、`ToolContext`、`ToolResult`、`ToolError` |
| `tools/registry.py` | 白名单、启停、参数校验、超时、截断、错误归一；`build_default_registry` 装配三个工具 |
| `tools/calculator.py` | AST 白名单计算器，禁止 `eval/exec` |
| `tools/document_search.py` | 只检索本轮 `attachment_ids`，`file_ids` 只能收窄 |
| `tools/web_search.py` | 复用 P1 `SearchService`（Tavily + SerpApi 兜底） |
| `ai/prompts/creation_modes.py` | “帮我写作”提示词（五类意图）；写作模式禁用 Agent/MCP |
| `tools/mcp.py` | MCP tool 适配器 + 资源/prompt 元工具 |
| `mcp/manager.py` | 进程级 MCPManager、每 server worker、Stdio 会话/命令队列 |
| `mcp/config.py` | `mcp_servers.json` 加载、占位符、安全 env allowlist |
| `mcp/naming.py` / `mcp/content.py` | 工具名规范化 / content-resource-prompt 文本转换 |
| `schemas/chat.py` | 请求契约 + SSE 载荷；**已无 `agent_mode`** |
| `api/v1/endpoints/chat.py` | `POST /conversations/{id}/messages/stream`、`/regenerate` |
| `api/v1/endpoints/system.py` | `GET /capabilities`（`memory=true`、`mcp=true`） |
| `api/v1/endpoints/mcp.py` | `GET /mcp/servers`（只读状态） |
| `scripts/mcp_demo_server.py` | 离线 FastMCP demo（tools/resources/prompts） |
| `api/v1/endpoints/settings.py` | `GET/PATCH /settings`（记忆开关） |
| `api/v1/endpoints/memories.py` | `DELETE /memories`（清空全部） |
| `services/memory_service.py` | 注入上下文、清空、后台提炼；默认开启 |
| `services/memory_selection.py` | 纯函数：打分/选择/提示词块/JSON 解析/节流 |
| `services/settings_service.py` | 用户设置读取与开关更新 |
| `ai/providers/` | mock / OpenAI 兼容 adapter；`ChatOptions.tools`、流式 `delta.tool_calls`；`ChatMessage.images` 视觉消息 |
| `rag/images.py` | 图片扩展名白名单、Pillow 校验、送模型前缩放/重编码、生成图字节校验 |
| `services/vision_service.py` | 历史图片收集、归属校验、张数/字节上限、构造 `ImageInput` |
| `images/` | 图片生成供应商抽象；`volcengine.py`（Seedream）、`mock.py`、`registry.py` |
| `services/image_generation_service.py` | 生图配额、参考图、调用供应商、校验落盘、生成图清理 |
| `api/v1/sse.py` | SSE 编码；图片生成期间输出 `: keepalive` 注释 |
| `search/` | P1.5 查询规划、排序、正文抽取、缓存、Tavily/SerpApi |
| `rag/` | 解析、切块、关键词检索、引用校验 |
| `core/config.py` | `TOOLS_ENABLED`、`AGENT_MAX_TOOL_CALLS`、超时等 |

### 前端（`frontend/src/`）

| 位置 | 作用 |
|---|---|
| `components/chat/ChatInput.vue` | 输入区；**只剩联网搜索开关** + 附件上传 |
| `views/ChatView.vue` | 会话加载、发送/重新生成 |
| `views/SettingsView.vue` | 设置页：记忆开关、条数、清空全部、MCP 只读状态 |
| `views/ChatView.vue` | 写作模式本地持久化、首次发送迁移、传 mode |
| `components/chat/ChatInput.vue` | “帮我写作”入口/chip、写作占位符、发送带 mode |
| `utils/chat-mode.ts` | chat/write/image 的模式标签/占位符/localStorage key/metadata 解析 |
| `utils/writing-mode.ts` | 兼容层，转发到 `chat-mode.ts` |
| `components/chat/ImageGallery.vue` | 助手生成图画廊：大图/下载/新窗口 |
| `api/files.ts` | 上传/元数据；`fileContentUrl()` 供缩略图与下载 |
| `stores/chat.ts` | 临时消息、SSE 处理、来源/工具状态合并；metadata 带 mode |
| `stores/settings.ts` | 记忆开关/条数/清空状态 |
| `stores/mcp.ts` / `api/mcp.ts` | MCP 只读状态 |
| `utils/tool-label.ts` | 本地/MCP 工具名展示 |
| `components/chat/ToolStatus.vue` | 工具状态条（名称/参数/耗时/失败） |
| `components/chat/MessageBubble.vue` | 助手气泡中的来源与工具状态 |
| `types/chat.ts` | 请求与 SSE 类型；**已无 `AgentMode`** |
| `types/capability.ts` | `/capabilities` 类型；**已无 `agent_mode`** |

### 文档

- `docs/API-SPEC.md`：HTTP/SSE 契约（请求、事件、错误码）。
- `docs/AGENT-TOOL-PROTOCOL.md`：工具协议、循环语义、安全边界、MCP 适配。
- `docs/MCP.md`：MCP Stdio 配置、架构、安全与演示。
- `docs/P2-EVALUATION.md`：P2 评测结果与回归策略。
- `docs/DEVELOPMENT-ROADMAP.md`：P0–P7 路线图。
- `docs/PRD-AND-TECHNICAL-PLAN.md`：产品与技术方案。

## 常用命令

```bash
# 后端
cd backend
.venv/Scripts/python.exe -m pytest tests/unit
.venv/Scripts/python.exe -m pytest tests/integration   # 需要 TEST_DATABASE_URL/MySQL
.venv/Scripts/python.exe scripts/eval_p2.py --mode mock
.venv/Scripts/python.exe scripts/eval_p2.py --mode real
.venv/Scripts/python.exe scripts/eval_p4.py --mode mock
.venv/Scripts/python.exe scripts/eval_p4.py --mode real

# 前端
cd frontend
npm test
npm run type-check
npm run build
```

启动开发环境见 `README.md` 的“本地运行”。

## 已知边界与技术债

- 工具消息不写入 `messages`，后续轮次不重放工具上下文。
- 检索是关键词 + 中文 bigram，无向量/embedding；`rag/` 的 `Retriever` 是将来替换的接缝。
- 真实 web 评测非确定性且偏慢（搜索重试）。
- 图片：只收 PNG/JPEG/WebP/GIF，不收 SVG/BMP；扫描版 PDF 仍不 OCR。Seedream 的模型 ID/参考图字段以方舟控制台实测为准；生图模式不继承多轮“继续改同一张”的上下文，也不用 LLM 改写提示词。
- 语音（ASR/TTS）尚未做，顺延 P4b。
- `ChatMode` 枚举已冻结但行为仍是普通 chat（创作模式未做）。
- 长期记忆默认开启；本轮只能看条数并清空全部，不能逐条查看/编辑/删除，也没有自定义指令。
- 自动提炼会额外调用模型；mock provider 不会产生真实记忆，真实验收需 `LLM_PROVIDER=deepseek`。
- 旧测试债已在本轮修复：`test_agent_chat_api.py`、`test_chat_search_api.py`、`eval_p2.py` 的 `agent_mode` 与 P1 分流断言。

## 决策记录

- **不新增工具**：现有计算器/文档检索/联网搜索覆盖核心场景；先稳定自动选择。
- **保留联网搜索开关**：外部请求有成本和隐私影响，用户授权后才暴露 `web_search`。
- **附件混合检索**：预检索保证文件问答稳定，`document_search` 保留给追问/补充。
- **`TOOLS_ENABLED` 作为 kill switch**：为空时完整回落 P1，便于排障与灰度。
- **不把 `agent_mode` 写回请求**：前端不再暴露实现概念；旧客户端多传字段会被忽略。
- **视觉用 DeepSeek `deepseek-flash`**：复用现有 key，单图约 384 tokens；视觉 base_url/key/model 可独立配置，换供应商不改代码。
- **生图用 Seedream（方舟）**：国内价格低、用户有免费额度；适配器隔离模型 ID 与参数。`IMAGE_PROVIDER=mock` 用于零成本联调。
- **图片不进文本 RAG**：图片没有分块；`kind` 显式区分 `document/image/generated`，避免把生成图或参考图误当资料检索。
- **带图轮次禁用 Agent/MCP**：图片 + function calling 的兼容性不稳定；图片请求仍可走 P1 的联网搜索。

## 下一步

- 创作模式后续：翻译、brainstorm、study；如需可再加语言选择器或子模式。
- 自定义指令、记忆列表/单条编辑删除（如果后续需要）。
- 真实模型下跑一次记忆提炼/注入验收，并把结果补到 `docs/P3-MEMORY.md`。
- MCP 后续：HTTP/SSE 传输、`list_changed` 热更新/重启、插件 manifest、工作模式、per-user 隔离。
- P4b：语音输入/朗读（ASR/TTS）；生图多轮改图、提示词润色、放大/抠图。
