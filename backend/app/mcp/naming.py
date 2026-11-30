"""MCP 工具名规范化。

模型和 OpenAI 兼容接口只接受较短的工具名；MCP 原始名字可能带 `.`、`-`、
中文或很长。统一映射成 `mcp__<server>__<tool>`，保证：
- 只含 `[a-z0-9_]`，以字母开头，长度 <= 64；
- server/tool slug 内部不会出现连续 `__`，前端可以按这个名字拆回 server/tool；
- 冲突时追加短 hash，绝不静默覆盖。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

MAX_TOOL_NAME_CHARS = 64
_SEPARATOR = "__"
_PREFIX = "mcp" + _SEPARATOR
_INVALID = re.compile(r"[^a-z0-9_]+")
_REPEATED_UNDERSCORES = re.compile(r"_+")

MCP_LIST_RESOURCES = "mcp_list_resources"
MCP_READ_RESOURCE = "mcp_read_resource"
MCP_LIST_PROMPTS = "mcp_list_prompts"
MCP_GET_PROMPT = "mcp_get_prompt"
META_TOOL_NAMES = (
    MCP_LIST_RESOURCES,
    MCP_READ_RESOURCE,
    MCP_LIST_PROMPTS,
    MCP_GET_PROMPT,
)


def _short_hash(value: str, length: int = 6) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def sanitize_component(value: str, *, fallback_prefix: str) -> str:
    normalized = unicodedata.normalize("NFKC", value or "").lower()
    normalized = _INVALID.sub("_", normalized)
    normalized = _REPEATED_UNDERSCORES.sub("_", normalized).strip("_")
    if not normalized:
        normalized = f"{fallback_prefix}_{_short_hash(value or fallback_prefix)}"
    if not normalized[0].isalpha():
        normalized = f"{fallback_prefix}_{normalized}"
    return normalized


def build_tool_name(server: str, tool: str, used: set[str]) -> str:
    """生成稳定、唯一的模型可见工具名。"""
    server_slug = sanitize_component(server, fallback_prefix="server")[:24]
    tool_slug = sanitize_component(tool, fallback_prefix="tool")[:30]
    base = f"{_PREFIX}{server_slug}{_SEPARATOR}{tool_slug}"

    if len(base) <= MAX_TOOL_NAME_CHARS:
        candidate = base
    else:
        digest = _short_hash(f"{server}\0{tool}")
        room = MAX_TOOL_NAME_CHARS - len(_PREFIX) - len(server_slug) - 2 - 7
        candidate = f"{_PREFIX}{server_slug}{_SEPARATOR}{tool_slug[:max(1, room)]}_{digest}"

    if candidate not in used:
        used.add(candidate)
        return candidate

    # 正常情况下不会走到这里；仍然保证唯一，给冲突项追加更长的 hash。
    for length in (8, 10, 12):
        digest = _short_hash(f"{server}\0{tool}\0{length}", length)
        room = MAX_TOOL_NAME_CHARS - len(_PREFIX) - len(server_slug) - 2 - length - 1
        candidate = (
            f"{_PREFIX}{server_slug}{_SEPARATOR}"
            f"{tool_slug[:max(1, room)]}_{digest}"
        )
        if candidate not in used:
            used.add(candidate)
            return candidate

    raise ValueError(f"无法为 MCP 工具生成唯一名称：{server}/{tool}")
