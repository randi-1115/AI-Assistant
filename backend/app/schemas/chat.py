"""聊天请求契约，以及 SSE 事件的载荷结构。

SSE 事件名和字段与 docs/API-SPEC.md 一一对应；前端 types/chat.ts 是它的镜像，
两边改动必须同步。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.ai.providers.base import ChatUsage

MAX_MESSAGE_CHARS = 10000


class ChatMode(StrEnum):
    """对话模式。`image` 是 P4 的图片生成模式；其余创作模式保留枚举。"""

    CHAT = "chat"
    WRITE = "write"
    IMAGE = "image"
    POLISH = "polish"
    SUMMARIZE = "summarize"
    TRANSLATE = "translate"
    BRAINSTORM = "brainstorm"
    STUDY = "study"


class SearchMode(StrEnum):
    AUTO = "auto"
    OFF = "off"


class ChatStreamRequest(BaseModel):
    # 允许空正文：用户可以只发图片不打字（必须至少带一个附件）。
    content: str = Field(default="", max_length=MAX_MESSAGE_CHARS)
    # 显式附带的文件；只有这些文件参与本轮检索。
    attachment_ids: list[int] = Field(default_factory=list, max_length=10)
    mode: ChatMode = ChatMode.CHAT
    # 默认关闭：联网搜索会产生外部请求与费用，必须由用户显式开启。
    # 它只授权 web_search 工具，是否真的调用由模型决定。
    search_mode: SearchMode = SearchMode.OFF
    # 工具能力不再由请求选择：后端按 TOOLS_ENABLED 自动装配，模型按需调用。

    @model_validator(mode="after")
    def _validate_content(self) -> "ChatStreamRequest":
        stripped = self.content.strip()
        if not stripped and not self.attachment_ids:
            raise ValueError("消息内容或附件至少提供一个")
        if self.mode == ChatMode.IMAGE and not stripped:
            raise ValueError("图片生成模式需要输入提示词")
        return self


class UsagePayload(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None


class MessageStartPayload(BaseModel):
    user_message_id: int
    assistant_message_id: int


class TokenPayload(BaseModel):
    text: str


class MessageEndPayload(BaseModel):
    finish_reason: str
    usage: UsagePayload | None = None


class SSEErrorPayload(BaseModel):
    code: str
    message: str
    request_id: str


class FileSourcePayload(BaseModel):
    """文件来源。文件没有下载端点，url 明确为 None；不伪造空链接。"""

    kind: Literal["file"] = "file"
    file_id: int
    chunk_index: int
    title: str
    url: Literal[None] = None
    section_title: str | None = None
    snippet: str | None = None
    score: float
    excerpt_number: int | None = None
    citation_label: str | None = None


class WebSourcePayload(BaseModel):
    """联网搜索来源。url 必填，前端渲染为可点击链接。"""

    kind: Literal["web"] = "web"
    title: str
    url: str
    snippet: str | None = None
    published_date: str | None = None
    domain: str | None = None
    score: float | None = None


# SSE source 事件的两种载荷。实际发送的是 dict，保留联合类型供契约参考。
SourcePayload = FileSourcePayload | WebSourcePayload


class ToolStatusPayload(BaseModel):
    """工具执行状态。running 只作为流式瞬态事件，不落库。

    超时保持 status=failed + error_code=timeout，前端据此显示"执行超时"。
    """

    tool: str
    status: Literal["running", "done", "empty", "unavailable", "failed"]
    message: str | None = None
    provider: str | None = None
    call_id: str | None = None
    arguments_summary: str | None = None
    duration_ms: int | None = None
    error_code: str | None = None


class ImageStatusPayload(BaseModel):
    """图片生成进度。running 是瞬态；终态由 image / message_end / error 表达。"""

    status: Literal["running", "done"]
    message: str | None = None
    count: int | None = None


class GeneratedImagePayload(BaseModel):
    """一张生成完成的图片，前端用 GET /files/{file_id}/content 展示。"""

    file_id: int
    mime_type: str
    width: int | None = None
    height: int | None = None
    revised_prompt: str | None = None
    index: int = 0


def dump_usage(usage: ChatUsage | None) -> dict[str, int | None] | None:
    """用量拿不到就返回 None——绝不填 0 冒充。"""
    return None if usage is None else usage.as_dict()
