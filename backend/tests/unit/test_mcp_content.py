"""MCP content/resource/prompt 到模型文本的转换。"""

from __future__ import annotations

from mcp.types import (
    AudioContent,
    BlobResourceContents,
    CallToolResult,
    EmbeddedResource,
    GetPromptResult,
    ImageContent,
    PromptMessage,
    ReadResourceResult,
    ResourceLink,
    TextContent,
    TextResourceContents,
)
from pydantic import AnyUrl

from app.mcp.content import (
    TRUNCATION_MARKER,
    call_result_to_text,
    content_blocks_to_text,
    prompt_messages_to_text,
    resource_contents_to_text,
    truncate_text,
)


def test_text_and_non_text_blocks_are_converted_safely() -> None:
    text = content_blocks_to_text(
        [
            TextContent(type="text", text="hello"),
            ImageContent(type="image", data="abc", mimeType="image/png"),
            AudioContent(type="audio", data="abc", mimeType="audio/wav"),
            ResourceLink(
                type="resource_link",
                name="readme",
                uri=AnyUrl("demo://readme"),
                mimeType="text/plain",
            ),
            EmbeddedResource(
                type="resource",
                resource=TextResourceContents(
                    uri=AnyUrl("demo://x"), text="embedded", mimeType="text/plain"
                ),
            ),
        ],
        max_chars=1000,
    )
    assert "hello" in text
    assert "[图片内容已省略" in text
    assert "[音频内容已省略" in text
    assert "[资源链接] readme" in text
    assert "embedded" in text


def test_blob_resource_is_not_inlined() -> None:
    text = resource_contents_to_text(
        [
            BlobResourceContents(
                uri=AnyUrl("demo://blob"), blob="Zm9v", mimeType="application/octet-stream"
            )
        ],
        max_chars=1000,
    )
    assert "二进制内容已省略" in text
    assert "Zm9v" not in text


def test_call_result_uses_structured_content_when_text_missing() -> None:
    result = CallToolResult(content=[], structuredContent={"answer": 42})
    text = call_result_to_text(result, max_chars=1000)
    assert '"answer": 42' in text


def test_prompt_messages_include_roles_and_description() -> None:
    result = GetPromptResult(
        description="模板",
        messages=[
            PromptMessage(role="user", content=TextContent(type="text", text="hello prompt"))
        ],
    )
    text = prompt_messages_to_text(
        result.messages, description=result.description, max_chars=1000
    )
    assert "模板" in text
    assert "[user] hello prompt" in text


def test_truncation_marker_and_read_result() -> None:
    assert truncate_text("x" * 20, 10).endswith(TRUNCATION_MARKER)
    result = ReadResourceResult(
        contents=[
            TextResourceContents(
                uri=AnyUrl("demo://readme"), text="content", mimeType="text/plain"
            )
        ]
    )
    text = resource_contents_to_text(result.contents, max_chars=1000)
    assert "demo://readme" in text
    assert "content" in text
