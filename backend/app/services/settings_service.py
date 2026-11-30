"""用户设置编排。

P3 简化版只有长期记忆开关。没有 settings 行时视为默认开启；GET 不写库。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user_setting import UserSetting
from app.repositories.memory_repo import MemoryRepository
from app.repositories.user_setting_repo import UserSettingRepository
from app.schemas.settings import SettingsRead, SettingsUpdate


def is_memory_enabled(setting: UserSetting | None) -> bool:
    """没有行 = 默认开启；只有显式写入 False 才算关闭。"""
    return True if setting is None else bool(setting.memory_enabled)


class SettingsService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.settings = UserSettingRepository(session)
        self.memories = MemoryRepository(session)

    async def get_user_settings(self, user_id: int) -> SettingsRead:
        setting = await self.settings.get(user_id)
        return SettingsRead(
            memory_enabled=is_memory_enabled(setting),
            memory_total=await self.memories.count(user_id),
            memory_active=await self.memories.count(user_id, active_only=True),
        )

    async def update_settings(
        self, user_id: int, payload: SettingsUpdate
    ) -> SettingsRead:
        changes: dict[str, bool] = {}
        if "memory_enabled" in payload.model_fields_set and payload.memory_enabled is not None:
            changes["memory_enabled"] = payload.memory_enabled
        if changes:
            await self.settings.update(user_id, changes)
            await self.session.commit()
        return await self.get_user_settings(user_id)
