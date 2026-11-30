"""后台记忆提炼：默认开启、节流、去重、失败降级、数量上限。"""

from __future__ import annotations

from decimal import Decimal

from httpx import AsyncClient

from app.ai.providers.mock import MockProvider
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.user_setting import UserSetting
from app.repositories.memory_repo import MemoryRepository
from app.repositories.message_repo import MessageRepository
from app.services.memory_selection import content_hash
from app.services.memory_service import MemoryExtractionService
from tests.integration.conftest import create_conversation, current_user_id

MEMORY_JSON = (
    '{"memories":[{"content":"用户主要使用 Python","category":"fact","importance":0.9}]}'
)


class CountingMockProvider(MockProvider):
    def __init__(self, reply_template: str) -> None:
        super().__init__(reply_template=reply_template, chunk_size=4, stream_delay_ms=0)
        self.calls = 0

    async def chat(self, messages, options=None):  # type: ignore[override]
        self.calls += 1
        return await super().chat(messages, options)


async def add_turn(
    conversation_id: int, content: str, *, assistant_status: str = "complete"
) -> None:
    async with SessionLocal() as session:
        messages = MessageRepository(session)
        await messages.create(conversation_id, role="user", content=content)
        await messages.create(
            conversation_id,
            role="assistant",
            content="好的",
            status=assistant_status,
        )
        await session.commit()


async def seed_memory(user_id: int, content: str) -> None:
    async with SessionLocal() as session:
        await MemoryRepository(session).create(
            user_id,
            content=content,
            content_hash=content_hash(content),
            category="fact",
            importance=Decimal("0.8"),
        )
        await session.commit()


async def memory_count(user_id: int) -> int:
    async with SessionLocal() as session:
        return await MemoryRepository(session).count(user_id)


async def test_extracts_by_default_without_settings_row(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await add_turn(conversation["id"], "我是后端开发")
    await add_turn(conversation["id"], "我主要用 Python")

    provider = CountingMockProvider(MEMORY_JSON)
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    extracted = await service.extract_after_turn(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert extracted == 1
    assert provider.calls == 1
    assert await memory_count(user_id) == 1

    async with SessionLocal() as session:
        setting = await session.get(UserSetting, user_id)
        assert setting is not None
        assert setting.memory_enabled is True
        assert setting.memory_last_extracted_message_id is not None
        assert setting.memory_last_extracted_at is not None


async def test_requires_two_new_user_messages(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await add_turn(conversation["id"], "只有一条用户消息")

    provider = CountingMockProvider(MEMORY_JSON)
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    extracted = await service.extract_after_turn(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert extracted == 0
    assert provider.calls == 0


async def test_disabled_memory_skips_provider(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await add_turn(conversation["id"], "我是后端开发")
    await add_turn(conversation["id"], "我主要用 Python")

    async with SessionLocal() as session:
        session.add(UserSetting(user_id=user_id, memory_enabled=False))
        await session.commit()

    provider = CountingMockProvider(MEMORY_JSON)
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    extracted = await service.extract_after_turn(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert extracted == 0
    assert provider.calls == 0


async def test_interval_throttle_blocks_second_extraction(client: AsyncClient, monkeypatch):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await add_turn(conversation["id"], "我是后端开发")
    await add_turn(conversation["id"], "我主要用 Python")

    provider = CountingMockProvider(MEMORY_JSON)
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    assert (
        await service.extract_after_turn(
            conversation_id=conversation["id"], user_id=user_id
        )
        == 1
    )

    await add_turn(conversation["id"], "我还在用 Docker")
    await add_turn(conversation["id"], "项目是 AI 助手")
    monkeypatch.setattr(get_settings(), "memory_extraction_min_interval_seconds", 60)

    assert (
        await service.extract_after_turn(
            conversation_id=conversation["id"], user_id=user_id
        )
        == 0
    )
    assert provider.calls == 1


async def test_invalid_json_does_not_advance_cursor(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await add_turn(conversation["id"], "我是后端开发")
    await add_turn(conversation["id"], "我主要用 Python")

    provider = CountingMockProvider("这不是 JSON")
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    extracted = await service.extract_after_turn(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert extracted == 0
    assert provider.calls == 1
    async with SessionLocal() as session:
        setting = await session.get(UserSetting, user_id)
        assert setting is not None
        assert setting.memory_last_extracted_message_id is None
        assert setting.memory_last_extracted_at is not None


async def test_failed_assistant_message_is_not_extracted(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await add_turn(conversation["id"], "我是后端开发")
    await add_turn(conversation["id"], "我主要用 Python", assistant_status="failed")

    provider = CountingMockProvider(MEMORY_JSON)
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    extracted = await service.extract_after_turn(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert extracted == 0
    assert provider.calls == 0


async def test_near_duplicate_is_skipped_but_cursor_advances(client: AsyncClient):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await seed_memory(user_id, "用户主要使用 Python")
    await add_turn(conversation["id"], "我是后端开发")
    await add_turn(conversation["id"], "我主要用 Python")

    provider = CountingMockProvider(MEMORY_JSON)
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    extracted = await service.extract_after_turn(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert extracted == 0
    assert await memory_count(user_id) == 1
    async with SessionLocal() as session:
        setting = await session.get(UserSetting, user_id)
        assert setting is not None
        assert setting.memory_last_extracted_message_id is not None


async def test_active_cap_skips_new_rows_but_advances_cursor(
    client: AsyncClient, monkeypatch
):
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    await seed_memory(user_id, "用户偏好中文回答")
    await add_turn(conversation["id"], "我是后端开发")
    await add_turn(conversation["id"], "我主要用 Python")
    monkeypatch.setattr(get_settings(), "memory_max_active", 1)

    provider = CountingMockProvider(MEMORY_JSON)
    service = MemoryExtractionService(provider, session_factory=SessionLocal)
    extracted = await service.extract_after_turn(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert extracted == 0
    assert await memory_count(user_id) == 1
    async with SessionLocal() as session:
        setting = await session.get(UserSetting, user_id)
        assert setting is not None
        assert setting.memory_last_extracted_message_id is not None
