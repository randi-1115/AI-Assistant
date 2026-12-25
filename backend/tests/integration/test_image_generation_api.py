"""图片生成端到端：SSE 事件、落库、参考图、配额与重新生成。"""

from __future__ import annotations

import io
import json
from collections.abc import AsyncIterator

from httpx import AsyncClient
from PIL import Image
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.images.base import GeneratedImage, ImageGenerationProvider, ImageRequest
from app.images.registry import image_provider_dep
from app.main import app
from app.storage import get_storage
from tests.integration.conftest import attachment_row, create_conversation, upload_file


def png_bytes(color: tuple[int, int, int] = (10, 20, 30), size=(16, 16)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeImageProvider(ImageGenerationProvider):
    name = "fake-image"
    model = "fake-seedream"

    def __init__(self) -> None:
        self.requests: list[ImageRequest] = []

    async def generate(self, request: ImageRequest) -> list[GeneratedImage]:
        self.requests.append(request)
        return [
            GeneratedImage(
                data=png_bytes((len(request.prompt) % 255, 100, 150)),
                mime_type="image/png",
                width=16,
                height=16,
                revised_prompt=request.prompt,
            )
        ]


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


def enable_mock_image(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "image_provider", "mock")
    monkeypatch.setattr(settings, "image_model", "mock-seedream")
    monkeypatch.setattr(settings, "image_daily_limit", 20)


async def last_assistant(conversation_id: int) -> dict:
    async with SessionLocal() as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, content, status, metadata_json FROM messages "
                    "WHERE conversation_id = :cid AND role = 'assistant' "
                    "ORDER BY id DESC LIMIT 1"
                ),
                {"cid": conversation_id},
            )
        ).mappings().first()
    assert row is not None
    metadata = row["metadata_json"]
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    return {"id": row["id"], "content": row["content"], "status": row["status"], "metadata": metadata}


async def test_text_to_image_stream_and_persist(monkeypatch, client: AsyncClient):
    enable_mock_image(monkeypatch)
    provider = FakeImageProvider()
    app.dependency_overrides[image_provider_dep] = lambda: provider
    try:
        conversation = await create_conversation(client)
        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "一只在雪地里的猫", "mode": "image"},
        )
        assert response.status_code == 200, response.text
        events = sse_events(response.text)
        names = [name for name, _ in events]
        assert names[0] == "message_start"
        assert "image_status" in names
        assert "image" in names
        assert "message_end" in names

        image_payload = next(payload for name, payload in events if name == "image")
        file_id = image_payload["file_id"]
        row = await attachment_row(file_id)
        assert row is not None and row.kind == "generated"
        assert row.conversation_id == conversation["id"]
        assert get_storage().path_for(row.storage_key).is_file()

        served = await client.get(f"/api/v1/files/{file_id}/content")
        assert served.status_code == 200
        assert served.headers["content-type"] == "image/png"

        message = await last_assistant(conversation["id"])
        assert message["status"] == "complete"
        assert message["metadata"]["images"][0]["file_id"] == file_id
        assert "已生成 1 张图片" in message["content"]
    finally:
        app.dependency_overrides.pop(image_provider_dep, None)


async def test_reference_image_is_forwarded(monkeypatch, client: AsyncClient):
    enable_mock_image(monkeypatch)
    provider = FakeImageProvider()
    app.dependency_overrides[image_provider_dep] = lambda: provider
    try:
        conversation = await create_conversation(client)
        uploaded = await upload_file(
            client,
            name="ref.png",
            content=png_bytes((200, 10, 10)),
            conversation_id=conversation["id"],
        )
        assert uploaded.status_code == 201, uploaded.text
        reference_id = uploaded.json()["file_id"]

        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={
                "content": "把背景换成海边",
                "mode": "image",
                "attachment_ids": [reference_id],
            },
        )
        assert response.status_code == 200, response.text
        request = provider.requests[-1]
        assert len(request.references) == 1
        assert request.references[0].data
        assert request.references[0].mime_type.startswith("image/")
    finally:
        app.dependency_overrides.pop(image_provider_dep, None)


async def test_empty_prompt_is_rejected_before_stream(monkeypatch, client: AsyncClient):
    enable_mock_image(monkeypatch)
    app.dependency_overrides[image_provider_dep] = lambda: FakeImageProvider()
    try:
        conversation = await create_conversation(client)
        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "   ", "mode": "image"},
        )
        assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(image_provider_dep, None)


async def test_daily_quota_returns_stream_error(monkeypatch, client: AsyncClient):
    enable_mock_image(monkeypatch)
    monkeypatch.setattr(get_settings(), "image_daily_limit", 0)
    app.dependency_overrides[image_provider_dep] = lambda: FakeImageProvider()
    try:
        conversation = await create_conversation(client)
        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "一只猫", "mode": "image"},
        )
        assert response.status_code == 200
        events = sse_events(response.text)
        error = next(payload for name, payload in events if name == "error")
        assert error["code"] == "image_quota_exceeded"
        message = await last_assistant(conversation["id"])
        assert message["status"] == "failed"
    finally:
        app.dependency_overrides.pop(image_provider_dep, None)


async def test_regenerate_replaces_generated_image(monkeypatch, client: AsyncClient):
    enable_mock_image(monkeypatch)
    provider = FakeImageProvider()
    app.dependency_overrides[image_provider_dep] = lambda: provider
    try:
        conversation = await create_conversation(client)
        first = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "一只猫", "mode": "image"},
        )
        old_file_id = next(p for n, p in sse_events(first.text) if n == "image")["file_id"]
        assert await attachment_row(old_file_id) is not None

        again = await client.post(
            f"/api/v1/conversations/{conversation['id']}/regenerate"
        )
        assert again.status_code == 200, again.text
        events = sse_events(again.text)
        new_file_id = next(p for n, p in events if n == "image")["file_id"]
        assert new_file_id != old_file_id
        assert await attachment_row(old_file_id) is None
        assert await attachment_row(new_file_id) is not None
        message = await last_assistant(conversation["id"])
        assert message["metadata"]["images"][0]["file_id"] == new_file_id
    finally:
        app.dependency_overrides.pop(image_provider_dep, None)


async def test_document_attachment_rejected_in_image_mode(monkeypatch, client: AsyncClient):
    enable_mock_image(monkeypatch)
    app.dependency_overrides[image_provider_dep] = lambda: FakeImageProvider()
    try:
        conversation = await create_conversation(client)
        uploaded = await upload_file(
            client, name="notes.txt", content="文档".encode(), conversation_id=conversation["id"]
        )
        doc_id = uploaded.json()["file_id"]
        response = await client.post(
            f"/api/v1/conversations/{conversation['id']}/messages/stream",
            json={"content": "生成一张图", "mode": "image", "attachment_ids": [doc_id]},
        )
        assert response.status_code == 422
        assert "参考图片" in response.json()["error"]["message"]
    finally:
        app.dependency_overrides.pop(image_provider_dep, None)
