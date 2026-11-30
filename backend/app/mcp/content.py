"""把 MCP content/resource/prompt 结果转换为模型可读文本。

图片、音频、二进制 blob 不把 base64 塞进上下文（P4 视觉之前没有意义），
只保留占位说明；所有文本统一按字符上限截断。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from mcp.types import (
    AudioContent,
    BlobResourceContents,
    EmbeddedResource,
    ImageContent,
    PromptMessage,
    ResourceLink,
    TextContent,
    TextResourceContents,
)

TRUNCATION_MARKER = "…（已截断）"


def truncate_text(text: str, max_chars: int) -> str:
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars <= len(TRUNCATION_MARKER):
        return text[:max_chars]
    return text[: max_chars - len(TRUNCATION_MARKER)] + TRUNCATION_MARKER


def _resource_text(resource: Any) -> str:
    uri = str(getattr(resource, "uri", ""))
    mime = getattr(resource, "mimeType", None) or "unknown"
    if isinstance(resource, TextResourceContents):
        return f"[embedded resource] {uri} ({mime})\n{resource.text}"
    if isinstance(resource, BlobResourceContents):
        return f"[embedded resource] {uri} ({mime}) 二进制内容已省略"
    return f"[embedded resource] {uri} ({mime}) 内容不可读"


def content_blocks_to_text(blocks: Sequence[Any], *, max_chars: int) -> str:
    parts: list[str] = []
    for block in blocks:
        if isinstance(block, TextContent):
            parts.append(block.text)
        elif isinstance(block, ImageContent):
            parts.append(f"[图片内容已省略 mime={block.mimeType}]")
        elif isinstance(block, AudioContent):
            parts.append(f"[音频内容已省略 mime={block.mimeType}]")
        elif isinstance(block, ResourceLink):
            parts.append(f"[资源链接] {block.name} {block.uri}")
        elif isinstance(block, EmbeddedResource):
            parts.append(_resource_text(block.resource))
        else:
            parts.append("[不支持的内容类型]")
    return truncate_text("\n".join(part for part in parts if part), max_chars)


def call_result_to_text(result: Any, *, max_chars: int) -> str:
    text = content_blocks_to_text(result.content or [], max_chars=max_chars)
    if text:
        return text
    structured = getattr(result, "structuredContent", None)
    if structured is None:
        return ""
    try:
        return truncate_text(
            json.dumps(structured, ensure_ascii=False, default=str), max_chars
        )
    except (TypeError, ValueError):
        return ""


def resource_contents_to_text(contents: Sequence[Any], *, max_chars: int) -> str:
    parts: list[str] = []
    for item in contents:
        uri = str(getattr(item, "uri", ""))
        mime = getattr(item, "mimeType", None) or "unknown"
        if isinstance(item, TextResourceContents):
            parts.append(f"[resource] {uri} ({mime})\n{item.text}")
        elif isinstance(item, BlobResourceContents):
            parts.append(f"[resource] {uri} ({mime}) 二进制内容已省略")
        else:
            parts.append(f"[resource] {uri} ({mime}) 内容不可读")
    return truncate_text("\n\n".join(parts), max_chars)


def prompt_messages_to_text(
    messages: Sequence[PromptMessage],
    *,
    description: str | None,
    max_chars: int,
) -> str:
    parts: list[str] = []
    if description:
        parts.append(description)
    for message in messages:
        text = content_blocks_to_text([message.content], max_chars=max_chars)
        parts.append(f"[{message.role}] {text}")
    return truncate_text("\n".join(parts), max_chars)
