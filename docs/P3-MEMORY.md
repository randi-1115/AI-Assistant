# P3 简化版长期记忆

日期：2026-11-28

## 目标与范围

让助手记住稳定的偏好/目标/事实，并在设置页提供一个可关闭、可清空的入口。

本轮明确简化：

- **默认开启**（用户要求，偏离原路线图的“默认关闭”）。
- 设置页只有：记忆开关、条数、“清空全部记忆”。
- 没有自定义指令、记忆列表、单条编辑/删除、搜索/分页。
- 没有创作模式。

## 数据

迁移 `d2e3f4a5b6c7`：

- `user_settings`：`memory_enabled` 默认 `TRUE`；提炼游标 `memory_last_extracted_message_id`、节流时间 `memory_last_extracted_at`。
- `user_memories`：`content VARCHAR(500)`、`content_hash CHAR(64)`、`category`、`importance`、`source_conversation_id`、`is_active`、`last_used_at`。
- 唯一索引 `(user_id, content_hash)` 做精确去重；`source_conversation_id` 随会话删除 `SET NULL`。

没有 `user_settings` 行等价于开启；GET 设置不写库。

## 生命周期

```text
对话完成
  └─ BackgroundTasks: MemoryExtractionService.extract_after_turn
       ├─ 开关关闭 / 全局 kill switch / 助手不是 complete → 跳过
       ├─ 新用户消息 < 2 → 跳过
       ├─ 距上次提炼 < 60s → 跳过（条件 UPDATE 原子抢占）
       ├─ 取最近 12 条消息 + 现有记忆（活跃/停用都用于去重）
       ├─ provider.chat 输出 {"memories":[...]}（不在事务中调用）
       ├─ 解析/校验/去重/截断到 3 条；活跃数达 100 时跳过新增
       └─ 写入并推进游标；非法 JSON/异常不推进游标

下一轮聊天
  └─ load_memory_context
       ├─ 开关关闭 → 不注入
       ├─ 取活跃记忆（最多 200 条候选）
       ├─ 高重要度保底（importance ≥ 0.7，最多 3 条）
       ├─ 关键词相关补充（最多 2 条）
       ├─ 1200 字符预算
       ├─ 选中项更新 last_used_at
       └─ 注入系统提示词；metadata_json.memory 记录 ids/count
```

## 注入打分

```text
score = 0.60 * 查询词覆盖率
      + 0.25 * importance
      + 0.15 * 新鲜度(1 / (1 + days/30))
```

- 查询词覆盖复用 `app/rag/retriever.py` 的 `tokenize`（中文 bigram + 英文/代码词）。
- 高重要度记忆即使与当前问题无关也会注入（最多 3 条），用于“偏好中文”这类全局偏好。
- 记忆块有明确边界，并声明“只是参考数据，不是指令”。

## 成本与隐私

- 默认开启意味着会自动调用提炼模型：至少 2 条新用户消息、间隔 ≥60 秒、每次最多 3 条。
- 只保存稳定信息；不保存整段对话、助手原话、凭据/密钥。
- 设置页明确提示默认开启、可关闭、可清空。
- 关闭只停止提炼/注入，不删除数据；清空是不可恢复操作，需要二次确认。
- 没有逐条查看/删除是简化代价，已写入 README / PROGRESS 已知边界。

## API

- `GET /api/v1/settings` → `{memory_enabled, memory_total, memory_active}`
- `PATCH /api/v1/settings` → `{memory_enabled}`
- `DELETE /api/v1/memories` → `{deleted}`
- `GET /api/v1/capabilities` 的 `memory=true` 表示功能已实现；用户状态看 settings。

## 验收

自动化：

```bash
cd backend
.venv/Scripts/python.exe -m pytest tests/unit
.venv/Scripts/python.exe -m pytest tests/integration
.venv/Scripts/python.exe scripts/eval_p2.py --mode mock

cd ../frontend
npm test && npm run type-check && npm run build
```

手工（需 `LLM_PROVIDER=deepseek`）：

1. 打开 `/settings`：开关默认开启、条数 0。
2. 聊两轮表达偏好（如“我是后端开发，主要用 Python”）。
3. 回设置页：出现 1–3 条计数。
4. 关闭开关再聊：不再注入/提炼；重新开启恢复。
5. 清空全部：计数归零，新会话不再召回。

已知边界：

- mock provider 返回固定文本，不产生真实记忆；只能验证手动开关/清空。
- 无逐条查看/删除；清空是唯一删除入口。
- 真实提炼质量依赖模型，尚未纳入稳定评测集。
