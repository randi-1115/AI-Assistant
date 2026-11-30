"""用户设置 API：默认开启、开关持久化、读取不写库。"""

from __future__ import annotations

from httpx import AsyncClient

from app.db.session import SessionLocal
from app.models.user_setting import UserSetting
from tests.integration.conftest import current_user_id


async def test_memory_is_enabled_by_default_without_creating_row(client: AsyncClient):
    user_id = await current_user_id()
    async with SessionLocal() as session:
        assert await session.get(UserSetting, user_id) is None

    response = await client.get("/api/v1/settings")
    assert response.status_code == 200
    assert response.json() == {
        "memory_enabled": True,
        "memory_total": 0,
        "memory_active": 0,
    }

    # GET 是只读的，不应该顺手创建行。
    async with SessionLocal() as session:
        assert await session.get(UserSetting, user_id) is None


async def test_patch_can_disable_and_reenable_memory(client: AsyncClient):
    response = await client.patch("/api/v1/settings", json={"memory_enabled": False})
    assert response.status_code == 200
    assert response.json()["memory_enabled"] is False

    response = await client.get("/api/v1/settings")
    assert response.json()["memory_enabled"] is False

    response = await client.patch("/api/v1/settings", json={"memory_enabled": True})
    assert response.json()["memory_enabled"] is True

    user_id = await current_user_id()
    async with SessionLocal() as session:
        setting = await session.get(UserSetting, user_id)
        assert setting is not None
        assert setting.memory_enabled is True


async def test_empty_patch_returns_current_settings(client: AsyncClient):
    response = await client.patch("/api/v1/settings", json={})
    assert response.status_code == 200
    assert response.json()["memory_enabled"] is True


async def test_patch_rejects_invalid_type(client: AsyncClient):
    response = await client.patch(
        "/api/v1/settings", json={"memory_enabled": "not-a-bool"}
    )
    assert response.status_code == 422
