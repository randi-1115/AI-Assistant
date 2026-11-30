"""记忆注入：默认开启、关闭后停止、重新生成使用当前设置、metadata 记录。"""

from __future__ import annotations

from decimal import Decimal

from httpx import AsyncClient

from app.ai.providers.mock import MockProvider
from app.db.session import SessionLocal
from app.repositories.memory_repo import MemoryRepository
from app.repositories.message_repo import MessageRepository
from app.services.chat_service import ChatService
from app.services.memory_selection import content_hash
from tests.integration.conftest import create_conversation, current_user_id
from tests.integration.test_chat_stream_api import messages_of, parse_sse, payload


async def insert_memory(user_id: int, content: str, *, importance: float = 0.9) -> int:
    async with SessionLocal() as session:
        memory = await MemoryRepository(session).create(
            user_id,
            content=content,
            content_hash=content_hash(content),
            category="fact",
            importance=Decimal(str(importance)),
        )
        await session.commit()
        return memory.id


async def test_memory_is_injected_by_default(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    memory_id = await insert_memory(user_id, "用户主要使用 Python")

    service = ChatService(MockProvider(chunk_size=1, stream_delay_ms=0))
    prepared = await service.prepare_send(
        conversation_id=conversation["id"],
        user_id=user_id,
        content="帮我写一个 Python 脚本",
    )

    assert prepared.memory_enabled is True
    assert prepared.memory_ids == [memory_id]
    assert "用户主要使用 Python" in prepared.provider_messages[0].content


async def test_disabled_memory_is_not_injected(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await insert_memory(user_id, "用户主要使用 Python")
    await client.patch("/api/v1/settings", json={"memory_enabled": False})

    service = ChatService(MockProvider(chunk_size=1, stream_delay_ms=0))
    prepared = await service.prepare_send(
        conversation_id=conversation["id"],
        user_id=user_id,
        content="帮我写一个 Python 脚本",
    )

    assert prepared.memory_enabled is False
    assert prepared.memory_ids == []
    assert "用户主要使用 Python" not in prepared.provider_messages[0].content


async def test_regenerate_uses_current_memory_setting(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    memory_id = await insert_memory(user_id, "用户主要使用 Python")

    async with SessionLocal() as session:
        messages = MessageRepository(session)
        await messages.create(
            conversation["id"], role="user", content="帮我写一个 Python 脚本"
        )
        await messages.create(
            conversation["id"], role="assistant", content="好的", status="complete"
        )
        await session.commit()

    service = ChatService(MockProvider(chunk_size=1, stream_delay_ms=0))
    prepared = await service.prepare_regenerate(
        conversation_id=conversation["id"], user_id=user_id
    )
    assert prepared.memory_ids == [memory_id]
    assert "用户主要使用 Python" in prepared.provider_messages[0].content

    await client.patch("/api/v1/settings", json={"memory_enabled": False})
    prepared = await service.prepare_regenerate(
        conversation_id=conversation["id"], user_id=user_id
    )
    assert prepared.memory_ids == []
    assert "用户主要使用 Python" not in prepared.provider_messages[0].content


async def test_assistant_metadata_records_used_memory(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    memory_id = await insert_memory(user_id, "用户主要使用 Python")

    response = await client.post(
        f"/api/v1/conversations/{conversation['id']}/messages/stream",
        json={"content": "帮我写一个 Python 脚本"},
    )
    assert response.status_code == 200, response.text
    start = payload(parse_sse(response.text), "message_start")

    messages = await messages_of(client, conversation["id"])
    assistant = next(
        item for item in messages if item["id"] == start["assistant_message_id"]
    )
    assert assistant["metadata_json"]["memory"]["ids"] == [memory_id]
    assert assistant["metadata_json"]["memory"]["count"] == 1
