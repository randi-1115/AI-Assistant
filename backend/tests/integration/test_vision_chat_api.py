"""图片理解端到端：上传图片 → 聊天流 → 视觉 provider 收到 image part。"""

from __future__ import annotations

import io
import json
from collections.abc import AsyncIterator, Sequence

from httpx import AsyncClient
from PIL import Image
from sqlalchemy import text

from app.ai.providers.base import (
    Capability,
    ChatMessage,
    ChatOptions,
    ChatResult,
    LLMProvider,
    StreamEvent,
)
from app.ai.providers.registry import llm_provider_dep
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from tests.integration.conftest import (
    attachment_row,
    create_conversation,
    load_message,
    upload_file,
)


def png_bytes(size: tuple[int, int] = (32, 24)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (0, 200, 120)).save(buffer, format="PNG")
    return buffer.getvalue()


class RecordingVisionProvider(LLMProvider):
    name = "fake-vision"
    model = "fake-text-model"
    vision_model = "fake-vision-model"
    _capabilities = frozenset(
        {Capability.TEXT_CHAT, Capability.STREAMING, Capability.VISION}
    )

    def __init__(self) -> None:
        self.calls: list[list[ChatMessage]] = []

    async def chat(
        self, messages: Sequence[ChatMessage], options: ChatOptions | None = None
    ) -> ChatResult:
        self.calls.append(list(messages))
        return ChatResult(text="ok", model_name=self.model)

    async def stream_chat(
        self, messages: Sequence[ChatMessage], options: ChatOptions | None = None
    ) -> AsyncIterator[StreamEvent]:
        self.calls.append(list(messages))
        yield StreamEvent.token("我看到了图片。")
        yield StreamEvent.done("stop")


def sse_events(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.split("\n\n"):
        lines = [line for line in block.splitlines() if line]
        if not lines:
            continue
        name = next((line[7:] for line in lines if line.startswith("event: ")), None)
        data_line = next((line[6:] for line in lines if line.startswith("data: ")), None)
        if name and data_line:
            events.append((name, json.loads(data_line)))
    return events


async def test_image_chat_and_image_only(monkeypatch, client: AsyncClient):
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_vision_model", "fake-vision-model")
    provider = RecordingVisionProvider()
    app.dependency_overrides[llm_provider_dep] = lambda: provider
    try:
        conversation = await create_conversation(client)
        uploaded = await upload_file(
            client, name="photo.png", content=png_bytes(), conversation_id=conversation["id"]
        )
        assert uploaded.status_code == 201, uploaded.text
        file_id = uploaded.json()["file_id"]
        assert uploaded.json()["kind"] == "image"

        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "这张图是什么颜色？", "attachment_ids": [file_id]},
        )
        assert response.status_code == 200, response.text
        events = sse_events(response.text)
        names = [name for name, _ in events]
        assert "message_start" in names and "message_end" in names
        assert any(name == "token" for name in names)

        # 后台自动标题也会调用 provider，取最近一次带图的主对话调用。
        call = next(c for c in reversed(provider.calls) if any(m.images for m in c))
        user_messages = [message for message in call if message.role == "user"]
        assert user_messages[-1].content == "这张图是什么颜色？"
        assert len(user_messages[-1].images) == 1
        assert user_messages[-1].images[0].data_url.startswith("data:image/")

        # 只发图不打字：content 为空也必须能发送，并带图给模型。
        only_image = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "", "attachment_ids": [file_id]},
        )
        assert only_image.status_code == 200, only_image.text
        call = next(c for c in reversed(provider.calls) if any(m.images for m in c))
        assert [m for m in call if m.role == "user"][-1].images

        async with SessionLocal() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT id FROM messages WHERE conversation_id = :cid "
                        "AND role = 'assistant' ORDER BY id DESC LIMIT 1"
                    ),
                    {"cid": conversation["id"]},
                )
            ).scalars().all()
        message = await load_message(rows[0])
        assert message.status == "complete"
        assert message.model_name == "fake-vision-model"
    finally:
        app.dependency_overrides.pop(llm_provider_dep, None)


async def test_write_mode_keeps_image_and_writing_prompt(monkeypatch, client: AsyncClient):
    monkeypatch.setattr(get_settings(), "llm_vision_model", "fake-vision-model")
    provider = RecordingVisionProvider()
    app.dependency_overrides[llm_provider_dep] = lambda: provider
    try:
        conversation = await create_conversation(client)
        uploaded = await upload_file(
            client, name="scene.png", content=png_bytes(), conversation_id=conversation["id"]
        )
        file_id = uploaded.json()["file_id"]
        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={
                "content": "根据这张图写一段游记",
                "attachment_ids": [file_id],
                "mode": "write",
            },
        )
        assert response.status_code == 200, response.text
        call = next(c for c in reversed(provider.calls) if "写作" in c[0].content)
        assert [m for m in call if m.role == "user"][-1].images
    finally:
        app.dependency_overrides.pop(llm_provider_dep, None)


async def test_empty_content_with_document_only_is_rejected(monkeypatch, client: AsyncClient):
    monkeypatch.setattr(get_settings(), "llm_vision_model", "fake-vision-model")
    app.dependency_overrides[llm_provider_dep] = lambda: RecordingVisionProvider()
    try:
        conversation = await create_conversation(client)
        uploaded = await upload_file(
            client, name="notes.txt", content="文档内容".encode(), conversation_id=conversation["id"]
        )
        file_id = uploaded.json()["file_id"]
        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "", "attachment_ids": [file_id]},
        )
        assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(llm_provider_dep, None)


async def test_capabilities_report_vision_from_provider(monkeypatch, client: AsyncClient):
    provider = RecordingVisionProvider()
    app.dependency_overrides[llm_provider_dep] = lambda: provider
    try:
        response = await client.get("/api/v1/capabilities")
        assert response.status_code == 200
        assert response.json()["vision"] is True
    finally:
        app.dependency_overrides.pop(llm_provider_dep, None)


async def test_image_attachment_stays_out_of_text_rag(monkeypatch, client: AsyncClient):
    """图片没有分块，不能出现在文件来源里。"""
    monkeypatch.setattr(get_settings(), "llm_vision_model", "fake-vision-model")
    provider = RecordingVisionProvider()
    app.dependency_overrides[llm_provider_dep] = lambda: provider
    try:
        conversation = await create_conversation(client)
        uploaded = await upload_file(
            client, name="photo.png", content=png_bytes(), conversation_id=conversation["id"]
        )
        file_id = uploaded.json()["file_id"]
        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "描述一下", "attachment_ids": [file_id]},
        )
        events = sse_events(response.text)
        assert not any(name == "source" for name, _ in events)
        row = await attachment_row(file_id)
        assert row is not None and row.kind == "image"
    finally:
        app.dependency_overrides.pop(llm_provider_dep, None)
