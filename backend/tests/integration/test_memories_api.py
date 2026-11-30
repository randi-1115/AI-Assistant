"""记忆清空 API：只删当前用户，关闭记忆也可以清空。"""

from __future__ import annotations

from decimal import Decimal

from httpx import AsyncClient

from app.db.session import SessionLocal
from app.models.user_setting import UserSetting
from app.repositories.memory_repo import MemoryRepository
from app.repositories.user_repo import UserRepository
from app.services.memory_selection import content_hash
from tests.integration.conftest import current_user_id


async def insert_memory(user_id: int, content: str, *, importance: float = 0.8) -> int:
    async with SessionLocal() as session:
        memory = await MemoryRepository(session).create(
            user_id,
            content=content,
            content_hash=content_hash(content),
            category="preference",
            importance=Decimal(str(importance)),
        )
        await session.commit()
        return memory.id


async def test_clear_all_memories_returns_count_and_keeps_other_users(
    client: AsyncClient,
):
    user_id = await current_user_id()
    await insert_memory(user_id, "用户偏好中文回答")
    await insert_memory(user_id, "用户主要使用 Python")

    async with SessionLocal() as session:
        other = await UserRepository(session).get_or_create(
            email="someone-else@local", display_name="另一个用户"
        )
        await session.commit()
        other_id = other.id
    await insert_memory(other_id, "别人的记忆")

    response = await client.delete("/api/v1/memories")
    assert response.status_code == 200
    assert response.json() == {"deleted": 2}

    settings = (await client.get("/api/v1/settings")).json()
    assert settings["memory_total"] == 0
    assert settings["memory_active"] == 0

    async with SessionLocal() as session:
        assert await MemoryRepository(session).count(other_id) == 1
        assert await MemoryRepository(session).count(user_id) == 0
        # 清空同时刷新提炼时间戳，防止清空后立刻又提炼旧对话。
        setting = await session.get(UserSetting, user_id)
        assert setting is not None
        assert setting.memory_last_extracted_at is not None


async def test_clear_works_even_when_memory_is_disabled(client: AsyncClient):
    user_id = await current_user_id()
    await insert_memory(user_id, "用户偏好中文回答")
    await client.patch("/api/v1/settings", json={"memory_enabled": False})

    response = await client.delete("/api/v1/memories")
    assert response.status_code == 200
    assert response.json() == {"deleted": 1}


async def test_settings_count_reflects_seeded_memories(client: AsyncClient):
    user_id = await current_user_id()
    await insert_memory(user_id, "用户偏好中文回答")

    response = await client.get("/api/v1/settings")
    body = response.json()
    assert body["memory_total"] == 1
    assert body["memory_active"] == 1
